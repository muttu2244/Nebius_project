"""Observation tests: the numbers the plan says to watch daily and weekly."""

from __future__ import annotations

import json

from agent.config import Settings
from agent.memory import MemoryStore
from agent.models import RunStats
from agent.observability import RunLogger, check_budget, format_stats_table


def test_fresh_install_reports_full_credits(settings: Settings, memory: MemoryStore):
    budget = check_budget(settings, memory)

    assert budget.ok is True
    assert budget.llm_fraction_remaining == 1.0
    assert budget.search_fraction_remaining == 1.0
    assert budget.llm_remaining == settings.nebius_credit_usd


def test_credit_gauge_warns_before_credits_run_out(tmp_path):
    tight = Settings(
        offline=True,
        run_date="2026-10-07",
        db_path=tmp_path / "agent.sqlite3",
        digests_dir=tmp_path / "digests",
        logs_dir=tmp_path / "logs",
        nebius_credit_usd=1.0,
        nebius_usd_per_million_tokens=0.55,
        tavily_credit_total=10,
    )
    memory = MemoryStore(tight.db_path)
    memory.record_run(
        RunStats(
            run_id="r1",
            run_date="2026-10-07",
            status="ok",
            searches=9,
            prompt_tokens=1_200_000,
            completion_tokens=600_000,
            estimated_usd=0.99,
        )
    )

    budget = check_budget(tight, memory)

    assert budget.ok is False
    assert len(budget.warnings) == 2
    assert any("Token Factory" in warning for warning in budget.warnings)
    assert any("Tavily" in warning for warning in budget.warnings)
    assert budget.llm_credit_spent > 0.9
    memory.close()


def test_stats_table_shows_one_row_per_run(memory: MemoryStore):
    memory.record_run(
        RunStats(
            run_id="r1",
            run_date="2026-10-07",
            status="ok",
            found=9,
            relevant=6,
            new_items=4,
            prompt_tokens=1200,
            completion_tokens=300,
            estimated_usd=0.0008,
            duration_seconds=13.4,
        )
    )
    table = format_stats_table([dict(row) for row in memory.recent_runs()])

    lines = table.splitlines()
    assert lines[0].startswith("date")
    assert "2026-10-07" in lines[2]
    assert "1500" in lines[2]  # combined token count
    assert "0.0008" in lines[2]


def test_stats_table_handles_no_runs_yet():
    assert "(no runs recorded yet)" in format_stats_table([])


def test_run_logger_appends_one_json_line_per_run(tmp_path):
    logger = RunLogger(tmp_path / "logs")
    logger.write(RunStats(run_id="r1", run_date="2026-10-07", status="ok"))
    logger.write(RunStats(run_id="r2", run_date="2026-10-08", status="empty"), extra={"offline": False})

    raw = logger.path.read_text(encoding="utf-8").strip().splitlines()
    assert len(raw) == 2
    records = [json.loads(line) for line in raw]
    assert records[0]["run_id"] == "r1"
    assert records[1]["offline"] is False
    assert logger.read_all() == records


def test_run_logger_skips_corrupt_lines(tmp_path):
    logger = RunLogger(tmp_path / "logs")
    logger.write(RunStats(run_id="r1", run_date="2026-10-07", status="ok"))
    with logger.path.open("a", encoding="utf-8") as handle:
        handle.write("{not json\n")

    assert len(logger.read_all()) == 1
