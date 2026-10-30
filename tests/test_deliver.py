"""Delivery tests. Nothing here touches the network."""

from __future__ import annotations

from agent.config import Settings
from agent.deliver import (
    compact_digest_text,
    post_webhook,
    send_failure_alert,
    to_whatsapp_style,
    write_digest_files,
)


def test_digest_files_are_written(settings: Settings):
    markdown_path, html_path = write_digest_files(
        "# digest\n- bullet\n", "<html></html>", settings, run_date="2026-10-07"
    )

    assert markdown_path == settings.digests_dir / "2026-10-07.md"
    assert html_path == settings.digests_dir / "2026-10-07.html"
    assert markdown_path.read_text(encoding="utf-8").startswith("# digest")
    assert html_path.read_text(encoding="utf-8") == "<html></html>"


def test_dry_run_writes_nothing(settings: Settings):
    paths = write_digest_files("x", "y", settings, run_date="2026-10-07", dry_run=True)

    assert paths == (None, None)
    assert list(settings.digests_dir.glob("*")) == []


def test_webhook_is_skipped_when_not_configured():
    assert post_webhook(None, "hello") == "skipped"
    assert post_webhook("", "hello") == "skipped"


def test_failure_alert_is_a_no_op_without_a_webhook(settings: Settings):
    assert send_failure_alert(settings, "run failed", "detail") == "skipped"


def test_whatsapp_style_downgrades_bold_and_compacts_text():
    text = "**Northwind AI** is hiring\n\n\n- bullet one\n\n- bullet two\n"
    compact = compact_digest_text(text)

    assert "\n\n\n" not in compact
    assert to_whatsapp_style(compact).startswith("*Northwind AI* is hiring")


def test_compact_text_is_capped():
    assert len(compact_digest_text("x" * 5000, max_chars=100)) == 100
