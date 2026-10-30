"""Memory tests: dedupe across days, day filtering, and usage totals."""

from __future__ import annotations

from agent.memory import MemoryStore, canonical_url_key
from agent.models import Judgement, RunStats, SearchResult, local_now, local_today, utc_now


def _result(url: str = "https://jobs.example.com/a/staff-ml", title: str = "Staff ML Engineer"):
    return SearchResult(title=title, url=url, snippet="Staff ML engineer", source_query="q")


def _judgement(relevant: bool = True, score: int = 9) -> Judgement:
    return Judgement(
        relevant=relevant,
        category="job",
        reason="fits",
        key_point="Staff ML role",
        company="Northwind AI",
        seniority="Staff",
        quality_score=score,
    )


def test_clock_helpers_agree_on_the_calendar_day():
    # run_date and first_seen must always land on the same day
    assert local_now().startswith(local_today())
    assert local_today().count("-") == 2 and len(local_today()) == 10
    # run start/finish stay absolute UTC instants
    assert utc_now().endswith("+00:00")


def test_canonical_url_key_strips_tracking_and_noise():
    noisy = "https://WWW.Example.com/jobs/staff-ml/?utm_source=x&dub_id=abc&ref=feed#apply"
    clean = "https://example.com/jobs/staff-ml"
    assert canonical_url_key(noisy) == canonical_url_key(clean)
    assert canonical_url_key("") == ""


def test_duplicate_posting_is_not_stored_twice(memory: MemoryStore):
    first = memory.save_item(_result(), _judgement(), run_id="r1", seen_at="2026-10-01T06:00:00+00:00")
    second = memory.save_item(
        _result("https://www.jobs.example.com/a/staff-ml/?utm_campaign=digest#top"),
        _judgement(),
        run_id="r2",
        seen_at="2026-10-02T06:00:00+00:00",
    )
    assert first is True
    assert second is False
    assert memory.item_count() == 1


def test_yesterdays_posting_does_not_reappear_in_todays_digest(memory: MemoryStore):
    memory.save_item(_result(), _judgement(), run_id="r1", seen_at="2026-10-01T06:00:00+00:00")

    # The next day's run matches the same posting again and must not re-report it.
    inserted = memory.save_item(
        _result(), _judgement(), run_id="r2", seen_at="2026-10-02T06:00:00+00:00"
    )

    assert inserted is False
    assert [row["run_id"] for row in memory.items_for_date("2026-10-01")] == ["r1"]
    assert memory.items_for_date("2026-10-02") == []
    assert memory.item_count() == 1


def test_items_for_date_can_include_irrelevant_rows(memory: MemoryStore):
    memory.save_item(_result(), _judgement(relevant=False, score=2), run_id="r1", seen_at="2026-10-07T06:00:00+00:00")
    assert memory.items_for_date("2026-10-07") == []
    assert len(memory.items_for_date("2026-10-07", only_relevant=False)) == 1


def test_usage_totals_sum_searches_tokens_and_cost(memory: MemoryStore):
    memory.record_run(
        RunStats(run_id="r1", run_date="2026-10-06", status="ok", searches=6, prompt_tokens=1000, completion_tokens=500, estimated_usd=0.001)
    )
    memory.record_run(
        RunStats(run_id="r2", run_date="2026-10-07", status="ok", searches=4, prompt_tokens=2000, completion_tokens=1000, estimated_usd=0.002)
    )

    totals = memory.usage_totals()
    assert totals.runs == 2
    assert totals.searches == 10
    assert totals.prompt_tokens == 3000
    assert round(totals.estimated_usd, 4) == 0.003

    recent = memory.usage_totals(since="2026-10-07")
    assert recent.runs == 1 and recent.searches == 4


def test_record_run_is_upsertable_for_retries(memory: MemoryStore):
    stats = RunStats(run_id="r1", run_date="2026-10-07", status="partial", relevant=1)
    memory.record_run(stats)
    stats.status = "ok"
    stats.relevant = 4
    memory.record_run(stats)

    runs = memory.recent_runs()
    assert len(runs) == 1
    assert runs[0]["status"] == "ok"
    assert runs[0]["relevant"] == 4
