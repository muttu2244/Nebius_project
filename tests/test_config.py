"""Configuration tests: env overrides, offline auto-detection, safe defaults."""

from __future__ import annotations

from pathlib import Path

from agent.config import (
    DEFAULT_JOB_QUERIES,
    DEFAULT_NEWS_QUERIES,
    PROJECT_ROOT,
    Settings,
    load_settings,
)

ENV_KEYS = (
    "NEBIUS_API_KEY",
    "NEBIUS_MODEL",
    "TAVILY_API_KEY",
    "JOB_QUERIES",
    "NEWS_QUERIES",
    "SENIORITY_KEYWORDS",
    "RESULTS_PER_QUERY",
    "MAX_RESULTS_PER_RUN",
    "MAX_FOLLOWUP_ROUNDS",
    "MIN_QUALITY_SCORE",
    "DB_PATH",
    "DIGESTS_DIR",
    "LOGS_DIR",
    "DIGEST_WEBHOOK_URL",
    "NEBIUS_CREDIT_USD",
    "TAVILY_CREDIT_TOTAL",
    "LOW_CREDIT_FRACTION",
    "RUN_DATE",
)


def _clean_env(monkeypatch) -> None:
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_missing_keys_fall_back_to_offline(monkeypatch, tmp_path: Path):
    _clean_env(monkeypatch)
    settings = load_settings(env_file=tmp_path / "missing.env")

    assert settings.offline is True
    assert settings.live_llm_ready is False
    assert settings.live_search_ready is False
    assert settings.db_path.parent == PROJECT_ROOT / "data"


def test_both_keys_present_means_live_mode(monkeypatch, tmp_path: Path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("NEBIUS_API_KEY", "nb-key")
    monkeypatch.setenv("TAVILY_API_KEY", "tv-key")

    settings = load_settings(env_file=tmp_path / "missing.env")

    assert settings.offline is False
    assert settings.live_llm_ready and settings.live_search_ready
    assert settings.nebius_base_url.startswith("https://api.tokenfactory.nebius.com")


def test_partial_keys_still_run_offline(monkeypatch, tmp_path: Path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("TAVILY_API_KEY", "tv-key")

    assert load_settings(env_file=tmp_path / "missing.env").offline is True


def test_offline_flag_overrides_present_keys(monkeypatch, tmp_path: Path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("NEBIUS_API_KEY", "nb-key")
    monkeypatch.setenv("TAVILY_API_KEY", "tv-key")

    assert load_settings(offline=True, env_file=tmp_path / "missing.env").offline is True


def test_query_lists_come_from_comma_separated_env(monkeypatch, tmp_path: Path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("JOB_QUERIES", " Staff ML Engineer , Principal AI Engineer ,")
    monkeypatch.setenv("NEWS_QUERIES", "")

    settings = load_settings(env_file=tmp_path / "missing.env")

    assert settings.job_queries == ("Staff ML Engineer", "Principal AI Engineer")
    assert settings.news_queries == DEFAULT_NEWS_QUERIES  # blank falls back to defaults
    assert settings.all_queries[:2] == settings.job_queries


def test_defaults_cover_the_target_roles(monkeypatch, tmp_path: Path):
    _clean_env(monkeypatch)
    settings = load_settings(env_file=tmp_path / "missing.env")

    joined = " ".join(settings.job_queries).lower()
    assert "staff" in joined and "principal" in joined and "architect" in joined
    assert settings.job_queries == DEFAULT_JOB_QUERIES


def test_bad_numbers_fall_back_instead_of_crashing(monkeypatch, tmp_path: Path):
    _clean_env(monkeypatch)
    monkeypatch.setenv("RESULTS_PER_QUERY", "not-a-number")
    monkeypatch.setenv("MAX_FOLLOWUP_ROUNDS", "3.0")
    monkeypatch.setenv("NEBIUS_CREDIT_USD", "12.5")

    settings = load_settings(env_file=tmp_path / "missing.env")

    assert settings.results_per_query == 5
    assert settings.max_followup_rounds == 3
    assert settings.nebius_credit_usd == 12.5


def test_paths_and_directories_are_created(tmp_path: Path):
    settings = Settings(
        offline=True,
        db_path=tmp_path / "data" / "agent.sqlite3",
        digests_dir=tmp_path / "digests",
        logs_dir=tmp_path / "logs",
    )
    settings.ensure_directories()

    assert settings.db_path.parent.is_dir()
    assert settings.digests_dir.is_dir()
    assert settings.logs_dir.is_dir()
