"""End-to-end pipeline tests: happy path, duplicates, empty day, and failures."""

from __future__ import annotations

import json

from agent.config import Settings
from agent.llm import LLMError
from agent.memory import MemoryStore
from agent.models import FollowUpPlan, Judgement, SearchResult
from agent.observability import RunLogger
from agent.offline import FakeLLM, FakeSearchClient
from agent.pipeline import run_pipeline


class EmptySearch:
    """A search provider that returns nothing at all today."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        self.calls.append(query)
        return []

    def search_news(self, query: str, max_results: int) -> list[SearchResult]:
        self.calls.append(query)
        return []


class BrokenSearch:
    def search(self, query: str, max_results: int) -> list[SearchResult]:
        raise RuntimeError("provider exploded")


class BrokenLLM(FakeLLM):
    def judge(self, result: SearchResult) -> Judgement:
        raise LLMError("model unreachable")


class BrokenSummarizer(FakeLLM):
    def summarize(self, items: list[Judgement], run_date: str) -> str:
        raise LLMError("summarizer unreachable")


class OneExtraRoundSearch(FakeSearchClient):
    """Only the follow-up query returns anything, to prove the loop runs."""

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        self.calls.append(query)
        if query == "AI Solutions Architect job opening":
            return [
                SearchResult(
                    title="Principal AI Architect",
                    url="https://jobs.example.com/followup/principal-architect",
                    snippet="Hiring a Principal AI Architect, remote, LLM platform, MLOps. Staff level pay.",
                    source_query=query,
                )
            ]
        return []


class NothingFoundLLM(FakeLLM):
    """Judges everything irrelevant, forcing the agent to widen the search."""

    def judge(self, result: SearchResult) -> Judgement:
        return Judgement(relevant=False, category="other", reason="not a fit", quality_score=1)

    def plan_followups(self, findings, already_asked, max_queries) -> FollowUpPlan:
        return FollowUpPlan(
            done=False,
            queries=["AI Solutions Architect job opening"][:max_queries],
            rationale="nothing useful yet",
        )


def test_full_run_writes_digest_and_records_history(settings: Settings, memory: MemoryStore):
    result = run_pipeline(
        settings,
        search=FakeSearchClient(settings),
        llm=FakeLLM(settings),
        memory=memory,
        logger=RunLogger(settings.logs_dir),
    )

    assert result.stats.status == "ok"
    assert result.offline is True
    assert result.stats.found == 21
    assert result.stats.relevant > 0
    assert result.stats.new_items == result.stats.relevant

    assert result.markdown_path and result.markdown_path.exists()
    assert result.html_path and result.html_path.exists()
    text = result.markdown_path.read_text(encoding="utf-8")
    assert "Roles worth a look" in text
    assert "Market signals" in text
    assert "junior" not in text.lower()
    assert "<strong>" in result.html_path.read_text(encoding="utf-8")

    run_row = memory.latest_run()
    assert run_row is not None
    assert run_row["status"] == "ok"
    assert run_row["digest_path"] == str(result.markdown_path)
    assert json.loads(run_row["queries"]) == list(settings.all_queries)

    # one JSONL line per run, ready for later analysis
    records = RunLogger(settings.logs_dir).read_all()
    assert len(records) == 1
    assert records[0]["run_id"] == result.stats.run_id
    assert records[0]["status"] == "ok"


def test_second_run_same_day_reports_no_new_items(settings: Settings, memory: MemoryStore):
    first = run_pipeline(settings, search=FakeSearchClient(settings), llm=FakeLLM(settings), memory=memory)
    second = run_pipeline(settings, search=FakeSearchClient(settings), llm=FakeLLM(settings), memory=memory)

    assert first.stats.new_items > 0
    assert second.stats.new_items == 0
    assert second.stats.duplicates == first.stats.found
    # nothing was re-judged, so a second run of the day costs almost nothing
    assert second.stats.judged == 0
    # every judged result is remembered (including the ones filtered out) so the
    # agent never pays to re-judge the same page tomorrow
    assert memory.item_count() == first.stats.judged
    # the digest still shows the day's findings, so a re-run is never an empty page
    assert len(second.items) == len(first.items)


def test_empty_day_is_reported_not_crashed(settings: Settings, memory: MemoryStore):
    result = run_pipeline(
        settings, search=EmptySearch(), llm=FakeLLM(settings), memory=memory
    )

    assert result.stats.status in {"empty", "failed"}
    assert result.stats.found == 0
    assert result.items == []
    assert "Nothing worth your time today." in result.markdown_path.read_text(encoding="utf-8")


def test_search_provider_error_is_recorded_and_run_survives(settings: Settings, memory: MemoryStore):
    result = run_pipeline(settings, search=BrokenSearch(), llm=FakeLLM(settings), memory=memory)

    assert result.stats.status in {"empty", "failed"}
    assert any("provider exploded" in note for note in result.stats.notes)
    # A search-provider error marks the run as failed; no digest is written.
    assert result.markdown_path is None


def test_model_failure_marks_run_failed_without_losing_the_record(settings: Settings, memory: MemoryStore):
    result = run_pipeline(settings, search=FakeSearchClient(settings), llm=BrokenLLM(settings), memory=memory)

    assert result.stats.status == "failed"
    assert result.stats.llm_failures == result.stats.found
    assert any("model failed" in note for note in result.stats.notes)
    assert memory.latest_run()["status"] == "failed"


def test_summarizer_failure_falls_back_to_a_plain_list(settings: Settings, memory: MemoryStore):
    result = run_pipeline(
        settings, search=FakeSearchClient(settings), llm=BrokenSummarizer(settings), memory=memory
    )

    assert result.stats.status == "partial"
    assert result.narrative.startswith("- ")
    assert "fell back to a plain list" in " ".join(result.stats.notes)


def test_agent_widens_the_search_by_itself(settings: Settings, memory: MemoryStore):
    search = OneExtraRoundSearch(settings)
    result = run_pipeline(settings, search=search, llm=NothingFoundLLM(settings), memory=memory)

    assert "AI Solutions Architect job opening" in search.calls
    assert result.stats.followup_queries == ["AI Solutions Architect job opening"]
    assert any("follow-up" in note for note in result.stats.notes)


def test_followup_rounds_are_capped(settings: Settings, memory: MemoryStore):
    capped = Settings(**{**settings.__dict__, "max_followup_rounds": 0})
    search = OneExtraRoundSearch(capped)
    run_pipeline(capped, search=search, llm=NothingFoundLLM(capped), memory=memory)

    assert "AI Solutions Architect job opening" not in search.calls
    assert set(search.calls) == set(capped.all_queries)


def test_digest_survives_local_midnight_ahead_of_utc(monkeypatch, settings: Settings, memory: MemoryStore):
    """Regression: a 07:00 run in a time zone ahead of UTC must not be empty.

    The digest day is the local calendar day; findings used to be stamped with
    the UTC day, so just after local midnight the two disagreed and every item
    was invisible to the digest.
    """

    run_date = "2026-10-08"
    settings = Settings(**{**settings.__dict__, "run_date": run_date})
    # local clock: 00:30 on the 8th in a UTC+6 zone, while UTC is still the 7th
    monkeypatch.setattr("agent.memory.local_now", lambda: f"{run_date}T00:30:00+06:00")
    monkeypatch.setattr("agent.memory.utc_now", lambda: "2026-10-07T18:30:00+00:00", raising=False)
    monkeypatch.setattr("agent.models.utc_now", lambda: "2026-10-07T18:30:00+00:00")

    result = run_pipeline(
        settings, search=FakeSearchClient(settings), llm=FakeLLM(settings), memory=memory
    )

    assert result.items, "a run just after local midnight must not produce an empty digest"
    assert result.stats.status == "ok"
    assert result.stats.new_items == result.stats.relevant
    assert "Roles worth a look" in result.markdown_path.read_text(encoding="utf-8")
    assert memory.items_for_date(run_date), "items must be filed under the local day"


def test_dry_run_writes_nothing(settings: Settings, memory: MemoryStore):
    result = run_pipeline(
        settings, search=FakeSearchClient(settings), llm=FakeLLM(settings), memory=memory, dry_run=True
    )

    assert result.markdown_path is None
    assert result.html_path is None
    assert list(settings.digests_dir.glob("*.md")) == []
    assert list(settings.digests_dir.glob("*.html")) == []
    assert result.stats.digest_path is None
    # the run is still remembered, which is the point of a rehearsal
    assert memory.latest_run()["status"] == "ok"
