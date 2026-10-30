"""Digest rendering: structure is deterministic, narrative is not."""

from __future__ import annotations

from agent.models import Judgement, RunStats
from agent.summarize import EMPTY_DIGEST_NOTE, build_digest_html, build_digest_markdown


def _job(**overrides) -> Judgement:
    base = dict(
        relevant=True,
        category="job",
        reason="senior role",
        key_point="Staff ML engineer on the LLM platform",
        company="Northwind AI",
        seniority="Staff",
        location="Remote",
        salary="EUR 160,000 - 200,000",
        quality_score=9,
    )
    base.update(overrides)
    return Judgement(**base)


def _news() -> Judgement:
    return Judgement(
        relevant=True,
        category="news",
        reason="market data",
        key_point="Senior AI pay up 9% year over year",
        quality_score=7,
    )


def _stats(**overrides) -> RunStats:
    base = dict(
        run_id="abc123",
        run_date="2026-10-07",
        status="ok",
        found=9,
        judged=9,
        relevant=3,
        new_items=2,
        searches=4,
        duration_seconds=12.5,
    )
    base.update(overrides)
    return RunStats(**base)


def test_markdown_has_a_section_per_category():
    markdown = build_digest_markdown([_job(), _news()], "- one useful bullet", _stats())

    assert markdown.startswith("# AI Job & Market Digest - 2026-10-07")
    assert "- one useful bullet" in markdown
    assert "## Roles worth a look" in markdown
    assert "## Market signals" in markdown
    assert "Northwind AI" in markdown
    assert "Staff, Remote, EUR 160,000 - 200,000" in markdown


def test_markdown_without_items_says_nothing_found():
    markdown = build_digest_markdown([], EMPTY_DIGEST_NOTE, _stats(status="empty", found=0, judged=0, relevant=0, new_items=0))
    assert EMPTY_DIGEST_NOTE in markdown
    assert "## Roles worth a look" not in markdown


def test_run_notes_are_appended():
    stats = _stats(notes=["search failed: quota exceeded", "agent chose a follow-up search round"])
    markdown = build_digest_markdown([_job()], "- bullet", stats)
    assert "## Run notes" in markdown
    assert "quota exceeded" in markdown


def test_html_escapes_untrusted_text_and_keeps_bullets():
    hostile = _news()
    hostile.key_point = "<script>alert('x')</script> & more"
    html = build_digest_html(build_digest_markdown([hostile], "- bullet", _stats()), _stats())

    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "<li>bullet</li>" in html
    assert html.startswith("<!DOCTYPE html>")
