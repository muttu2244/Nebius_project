"""Delivery: put the digest somewhere the user will actually see it.

Default is files on disk (a Markdown file and an HTML page to open). Optionally
it can POST a short text version to any webhook URL you already use -- for
example the existing WhatsApp digest pipeline. When the WhatsApp credentials
are set, the digest is delivered as a WhatsApp bot message (or a threaded
reply) instead of a plain webhook POST.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .config import Settings
from .models import Judgement

MAX_WHATSAPP_MESSAGE_CHARS = 4096


@dataclass
class DeliveryResult:
    markdown_path: Path | None = None
    html_path: Path | None = None
    webhook_status: str = "skipped"
    errors: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.errors is None:
            self.errors = []


def write_digest_files(
    markdown: str,
    html: str,
    settings: Settings,
    *,
    run_date: str,
    dry_run: bool = False,
) -> tuple[Path | None, Path | None]:
    """Write ``digests/<date>.md`` and ``digests/<date>.html``. Returns the paths."""

    if dry_run:
        return None, None
    settings.digests_dir.mkdir(parents=True, exist_ok=True)
    markdown_path = settings.digests_dir / f"{run_date}.md"
    html_path = settings.digests_dir / f"{run_date}.html"
    markdown_path.write_text(markdown, encoding="utf-8")
    html_path.write_text(html, encoding="utf-8")
    return markdown_path, html_path


def post_webhook(url: str | None, text: str, *, timeout: float = 15.0) -> str:
    """POST a JSON ``{"text": ..., "content": ...}`` payload; never raises."""

    if not url:
        return "skipped"
    payload = json.dumps({"text": text, "content": text}).encode("utf-8")
    request = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return f"http {response.status}"
    except urllib.error.HTTPError as exc:
        return f"failed: http {exc.code}"
    except Exception as exc:  # noqa: BLE001 - delivery must never kill a run
        return f"failed: {type(exc).__name__}"


def send_failure_alert(settings: Settings, subject: str, detail: str) -> str:
    """Tell the user a run failed so a silent stop is noticed within a day."""

    message = f"[ai-job-agent] {subject}\n\n{detail}"
    return post_webhook(settings.deliver_webhook_url, message, timeout=settings.http_timeout_seconds)


def whatsapp_phone_number(settings: Settings) -> str | None:
    """Return the WhatsApp E.164 number from settings, or None if not configured."""

    value = settings.whatsapp_phone_number
    if not value:
        return None
    digits = "".join(ch for ch in value if ch.isdigit())
    if not digits:
        return None
    return digits


def whatsapp_phone_number_id(settings: Settings) -> str | None:
    """Return Meta's phone number ID (the URL path node), or None if unset."""

    value = settings.whatsapp_phone_number_id
    return value.strip() if value and value.strip() else None


def whatsapp_access_token(settings: Settings) -> str | None:
    """Return the WhatsApp access token, or None if not configured."""

    value = settings.whatsapp_access_token
    return value if value else None


def _extract_access_token(response: dict[str, object]) -> str | None:
    """Try the common Bearer-token shapes before giving up."""

    for key in ("access_token", "token", "api_token", "auth_token"):
        if key in response and response[key]:
            return str(response[key])
    if "data" in response and isinstance(response["data"], dict):
        return _extract_access_token(response["data"])
    return None


def extract_access_token(response: str | dict[str, object]) -> str | None:
    """Best-effort token extraction from a WhatsApp token response."""

    if isinstance(response, dict):
        return _extract_access_token(response)
    return None


def _phone_safe(recipient: str | None) -> str | None:
    """Normalize the phone number to dots, allowing the Graph API's query-string form."""

    if not recipient:
        return None
    return recipient.replace(" ", "").replace("+", ".").replace(":", "")


def deliver_digest(
    settings: Settings,
    markdown: str,
    *,
    dry_run: bool = False,
) -> DeliveryResult:
    """Deliver the digest via WhatsApp or the generic webhook, never raises."""

    result = DeliveryResult()
    # The WhatsApp branch is chosen whenever it is configured at all; if the
    # phone number ID is missing, _deliver_whatsapp says so explicitly rather
    # than letting delivery look like a silent "skipped".
    if (
        not dry_run
        and settings.whatsapp_phone_number
        and settings.whatsapp_access_token
    ):
        status = _deliver_whatsapp(settings, markdown)
        result.webhook_status = status
        if status.startswith("failed"):
            result.errors.append(status)
    elif settings.deliver_webhook_url:
        status = post_webhook(
            settings.deliver_webhook_url,
            to_whatsapp_style(compact_digest_text(markdown)),
            timeout=settings.http_timeout_seconds,
        )
        result.webhook_status = status
        if status.startswith("failed"):
            result.errors.append(status)
    else:
        result.webhook_status = "skipped"
    return result


def _deliver_whatsapp(settings: Settings, markdown: str) -> str:
    """Send the daily digest to the configured WhatsApp number via the Graph API."""

    phone = whatsapp_phone_number(settings)

    phone_id = whatsapp_phone_number_id(settings)

    token = settings.whatsapp_access_token
    # Take only the version token: an inline comment left in the env value
    # (e.g. "18.0  # Meta Cloud API version") would otherwise end up in the URL.
    raw_version = (
        (settings.whatsapp_api_version or "18.0").split("#")[0].split()[0].strip() or "18.0"
    )
    # Graph only treats the segment as a version when it is "v"-prefixed; without
    # it the whole path becomes unknown components (OAuthException 2500).
    version = raw_version if raw_version.startswith("v") else f"v{raw_version}"

    if not phone or not token:
        return "failed: missing phone number or access token"

    if not phone_id:
        return (
            "failed: WHATSAPP_PHONE_NUMBER_ID is not set "
            "(Meta needs the phone number ID, not the phone number, in the URL)"
        )

    sent = 0
    last_status = 0
    for chunk in _chunks(markdown, MAX_WHATSAPP_MESSAGE_CHARS):
        payload = {"messaging_product": "whatsapp", "to": phone, "type": "text", "text": {"body": chunk}}
        url = f"https://graph.facebook.com/{version}/{phone_id}/messages"
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=settings.http_timeout_seconds) as response:
                raw = response.read().decode("utf-8", errors="replace")
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError:
                    parsed = {"raw": raw}
                if response.status < 300:
                    # Keep going: a long digest is split across several messages.
                    sent += 1
                    last_status = response.status
                    continue
                return f"failed: http {response.status} {json.dumps(parsed, ensure_ascii=False)[:200]}"
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = {"raw": raw}
            return f"failed: http {exc.code} {json.dumps(parsed, ensure_ascii=False)[:200]}"
        except Exception as exc:  # noqa: BLE001
            return f"failed: {type(exc).__name__}"

    if sent:
        return f"http {last_status} ({sent} message(s))"
    return "failed: no message was sent"


def _chunks(text: str, max_chars: int) -> list[str]:
    """Split text into chunks, never breaking a line."""

    chunks: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        if len(current) + len(line) + 1 > max_chars and current:
            chunks.append(current.rstrip("\n"))
            current = ""
        current += line
    if current:
        chunks.append(current.rstrip("\n"))
    return chunks


def compact_digest_text(narrative: str, *, max_chars: int = 1200) -> str:
    """A short plain-text version suitable for a chat message."""

    cleaned = [line.strip() for line in narrative.splitlines() if line.strip()]
    return "\n".join(cleaned)[:max_chars]


def to_whatsapp_style(text: str) -> str:
    """Cheap Markdown-ish conversion so chat clients render bullets nicely."""

    return "\n".join(line.replace("**", "*") for line in text.splitlines())
