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

from agent.config import Settings, _flag, load_settings  # noqa: E402
from agent.memory import MemoryStore  # noqa: E402


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Offline settings with all state redirected into the test's tmp_path."""

    # Load settings from the project-root .env file so the WhatsApp delivery
    # path is exercised with the user's real credentials.
    project_root = Path(__file__).resolve().parent.parent
    # Load settings from the project-root .env file so the WhatsApp delivery
    # path is exercised with the user's real credentials.
    settings = load_settings(
        offline=True,
        run_date="2026-10-07",
        env_file=project_root / ".env",
    )
    # Every test must point state at tmp_path, never the real database or digest
    # folder. `dataclasses.replace` is the cleanest way to override the three
    # path fields while keeping everything else (including WhatsApp creds) intact.
    try:
        from dataclasses import replace as _replace
    except ImportError:
        from dataclasses import replace  # py<3.12 fallback
    return _replace(
        settings,
        db_path=tmp_path / "data" / "agent.sqlite3",
        digests_dir=tmp_path / "digests",
        logs_dir=tmp_path / "logs",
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
