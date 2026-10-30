"""Shared test fixtures.

The agent package lives at the project root, so make sure it is importable no
matter how pytest was invoked, and provide settings pointed at tmp_path so tests
never touch the real database or digest folder.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.config import Settings  # noqa: E402
from agent.memory import MemoryStore  # noqa: E402


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Offline settings with all state redirected into the test's tmp_path."""

    return Settings(
        offline=True,
        run_date="2026-10-07",
        db_path=tmp_path / "data" / "agent.sqlite3",
        digests_dir=tmp_path / "digests",
        logs_dir=tmp_path / "logs",
        job_queries=("Staff Machine Learning Engineer job", "Lead MLOps Engineer job"),
        news_queries=("AI industry hiring trends",),
        results_per_query=3,
    )


@pytest.fixture
def memory(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    """A throwaway store whose "local day" is pinned to the fixture's run_date.

    Without this, findings would be stamped with the real calendar day and the
    date-filtered assertions would pass or fail depending on when the suite runs.
    """

    monkeypatch.setattr(
        "agent.memory.local_now", lambda: f"{settings.run_date}T07:00:00+00:00"
    )
    store = MemoryStore(settings.db_path)
    yield store
    store.close()
