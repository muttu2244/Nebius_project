"""Delivery: put the digest somewhere the user will actually see it.

Default is files on disk (a Markdown file and an HTML page to open). Optionally
it can POST a short text version to any webhook URL you already use -- for
example the existing WhatsApp digest pipeline.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .config import Settings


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


def compact_digest_text(narrative: str, *, max_chars: int = 1200) -> str:
    """A short plain-text version suitable for a chat message."""

    cleaned = [line.strip() for line in narrative.splitlines() if line.strip()]
    return "\n".join(cleaned)[:max_chars]


def to_whatsapp_style(text: str) -> str:
    """Cheap Markdown-ish conversion so chat clients render bullets nicely."""

    return "\n".join(line.replace("**", "*") for line in text.splitlines())
