"""Offline doubles must behave like the real thing at the interface level."""

from __future__ import annotations

import pytest

from agent.config import Settings
from agent.models import Judgement, SearchResult
from agent.offline import FakeLLM, FakeSearchClient


@pytest.fixture
def search(settings: Settings) -> FakeSearchClient:
    return FakeSearchClient(settings)


@pytest.fixture
def llm(settings: Settings) -> FakeLLM:
    return FakeLLM(settings)


def test_search_is_deterministic_and_reports_the_query(search: FakeSearchClient):
    first = search.search("Staff Machine Learning Engineer job", 3)
    second = search.search("Staff Machine Learning Engineer job", 3)
    assert [r.url for r in first] == [r.url for r in second]
    assert all(r.source_query == "Staff Machine Learning Engineer job" for r in first)
    assert all(r.url.startswith("https://") for r in first)


def test_search_returns_mix_of_good_and_junk(search: FakeSearchClient):
    results = search.search("Senior AI Engineer", 3)
    assert len(results) == 3
    assert any("bootcamp" in r.title.lower() for r in results)


def test_judge_accepts_a_senior_ai_role(search: FakeSearchClient, llm: FakeLLM):
    job = search.search("Staff Machine Learning Engineer job", 3)[0]
    judgement = llm.judge(job)
    assert judgement.relevant is True
    assert judgement.category == "job"
    assert judgement.quality_score >= 9
    assert judgement.company
    assert judgement.salary and judgement.salary.startswith("EUR ") and " - " in judgement.salary


def test_judge_rejects_junior_and_promotional_content(search: FakeSearchClient, llm: FakeLLM):
    junk = search.search("Staff Machine Learning Engineer job", 3)[-1]
    judgement = llm.judge(junk)
    assert judgement.relevant is False
    assert judgement.quality_score < 5


def test_judge_does_not_mistake_training_for_ai(llm: FakeLLM):
    result = SearchResult(
        title="Junior developer bootcamp course",
        url="https://ads.example.com/bootcamp",
        snippet="Become a developer in 12 weeks. Training included, entry level.",
        source_query="q",
    )
    assert llm.judge(result).relevant is False


def test_judge_treats_market_news_as_relevant(search: FakeSearchClient, llm: FakeLLM):
    news = search.search("AI industry hiring trends", 3)[1]
    judgement = llm.judge(news)
    assert judgement.relevant is True
    assert judgement.category == "news"


def test_followup_is_skipped_once_something_useful_is_found(search: FakeSearchClient, llm: FakeLLM):
    findings = [llm.judge(job) for job in search.search("Staff Machine Learning Engineer job", 3)]
    plan = llm.plan_followups(findings, ["Staff Machine Learning Engineer job"], 2)
    assert plan.done is True
    assert plan.queries == []


def test_followup_is_proposed_when_nothing_useful_surfaced(llm: FakeLLM):
    irrelevant = Judgement(relevant=False, category="other", reason="not a fit", quality_score=1)
    plan = llm.plan_followups([irrelevant], ["Staff Machine Learning Engineer job"], 2)
    assert plan.done is False
    assert plan.queries
    assert len(plan.queries) <= 2


def test_summarize_with_no_items_says_nothing_found(llm: FakeLLM):
    assert llm.summarize([], "2026-10-07") == "Nothing worth your time today."
