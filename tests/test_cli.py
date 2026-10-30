"""The ``check`` command: every tool tested on its own (plan Step 2).

A live ``run`` needs both keys, but ``check`` must prove whichever tool a key
IS present for -- a missing key fakes only that tool, never the whole command.
"""

from __future__ import annotations

from pathlib import Path

from agent.cli import cmd_check
from agent.config import Settings
from agent.llm import LLMError
from agent.models import Judgement, SearchResult


def _settings(tmp_path: Path, **overrides: object) -> Settings:
    base: dict[str, object] = {
        "offline": True,
        "run_date": "2026-10-07",
        "db_path": tmp_path / "data" / "agent.sqlite3",
        "digests_dir": tmp_path / "digests",
        "logs_dir": tmp_path / "logs",
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def test_no_keys_and_no_offline_flag_fails_with_guidance(tmp_path: Path, capsys) -> None:
    rc = cmd_check(_settings(tmp_path), force_offline=False)
    out = capsys.readouterr().out

    assert rc == 1
    assert "no credentials found" in out
    assert "--offline" in out


def test_forced_offline_passes_with_fakes_and_makes_no_calls(tmp_path: Path, capsys) -> None:
    rc = cmd_check(_settings(tmp_path, nebius_api_key="k"), force_offline=True)
    out = capsys.readouterr().out

    assert rc == 0
    assert "No live calls" in out
    assert "(fake)" in out


def test_nebius_only_checks_the_model_live(tmp_path: Path, monkeypatch, capsys) -> None:
    settings = _settings(tmp_path, offline=False, nebius_api_key="nb-key")

    class StubLLM:
        def __init__(self, s: Settings) -> None:
            pass

        def judge(self, result: SearchResult) -> Judgement:
            return Judgement(relevant=True, quality_score=7, reason="stub verdict")

    class NoLiveSearch:
        def __init__(self, *args: object, **kwargs: object) -> None:
            raise AssertionError("live Tavily client built without a key")

    monkeypatch.setattr("agent.cli.NebiusLLM", StubLLM)
    monkeypatch.setattr("agent.cli.TavilySearchClient", NoLiveSearch)

    rc = cmd_check(settings, force_offline=False)
    out = capsys.readouterr().out

    assert rc == 0
    assert "(live " in out  # the model really was exercised
    assert "TAVILY_API_KEY" in out  # and the gap is named
    assert "both tools responded" not in out


def test_tavily_only_checks_search_live(tmp_path: Path, monkeypatch, capsys) -> None:
    settings = _settings(tmp_path, offline=False, tavily_api_key="tv-key")

    class StubSearch:
        def __init__(self, api_key: str, *, timeout: float = 30.0) -> None:
            pass

        def search(self, query: str, max_results: int) -> list[SearchResult]:
            return [
                SearchResult(
                    title="Staff ML Engineer",
                    url="https://jobs.example.com/1",
                    snippet="staff ml",
                    source_query=query,
                )
            ]

    class NoLiveLLM:
        def __init__(self, *args: object, **kwargs: object) -> None:
            raise AssertionError("live LLM built without a key")

    monkeypatch.setattr("agent.cli.TavilySearchClient", StubSearch)
    monkeypatch.setattr("agent.cli.NebiusLLM", NoLiveLLM)

    rc = cmd_check(settings, force_offline=False)
    out = capsys.readouterr().out

    assert rc == 0
    assert "(live Tavily)" in out
    assert "NEBIUS_API_KEY" in out


def test_failing_live_model_returns_failure(tmp_path: Path, monkeypatch, capsys) -> None:
    settings = _settings(tmp_path, offline=False, nebius_api_key="nb-key")

    class BoomLLM:
        def __init__(self, s: Settings) -> None:
            pass

        def judge(self, result: SearchResult) -> Judgement:
            raise LLMError("endpoint unreachable")

    monkeypatch.setattr("agent.cli.NebiusLLM", BoomLLM)

    rc = cmd_check(settings, force_offline=False)
    out = capsys.readouterr().out

    assert rc == 1
    assert "tool check(s) failed" in out
