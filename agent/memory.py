"""Long-term memory: SQLite storage for findings and run history.

Two tables:

* ``items``  -- every judged result we have ever seen, keyed by a canonical URL
  so the same posting never appears twice across days (duplicate detection).
* ``runs``   -- one row per pipeline run: what it found, how long it took, how
  many credits it burned, and whether it succeeded. This is the observation
  layer.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .models import Judgement, RunStats, SearchResult, local_now

TRACKING_PREFIXES = ("utm_", "ref", "ref_src", "dub_id", "fbclid", "gclid", "mc_cid", "mc_eid")

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url_key TEXT NOT NULL UNIQUE,
    url TEXT NOT NULL,
    title TEXT,
    snippet TEXT,
    source_query TEXT,
    category TEXT,
    relevant INTEGER NOT NULL DEFAULT 0,
    reason TEXT,
    key_point TEXT,
    company TEXT,
    seniority TEXT,
    location TEXT,
    salary TEXT,
    tags TEXT,
    quality_score INTEGER DEFAULT 0,
    first_seen TEXT NOT NULL,
    run_id TEXT
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    run_date TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    queries TEXT,
    followup_queries TEXT,
    searches INTEGER DEFAULT 0,
    found INTEGER DEFAULT 0,
    duplicates INTEGER DEFAULT 0,
    judged INTEGER DEFAULT 0,
    relevant INTEGER DEFAULT 0,
    new_items INTEGER DEFAULT 0,
    llm_failures INTEGER DEFAULT 0,
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    estimated_usd REAL DEFAULT 0,
    duration_seconds REAL DEFAULT 0,
    digest_path TEXT,
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_items_first_seen ON items(first_seen);
CREATE INDEX IF NOT EXISTS idx_runs_date ON runs(run_date);
"""


def canonical_url_key(url: str) -> str:
    """Normalise a URL so tracking params and fragments don't create duplicates."""

    url = (url or "").strip()
    if not url:
        return ""
    parts = urlsplit(url)
    host = (parts.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/") or "/"
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not k.lower().startswith(TRACKING_PREFIXES)
    ]
    return urlunsplit((parts.scheme.lower(), host, path, urlencode(sorted(query)), ""))


@dataclass
class UsageTotals:
    searches: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_usd: float = 0.0
    runs: int = 0


class MemoryStore:
    """Small, dependency-free persistent store."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    # -- lifecycle ----------------------------------------------------------
    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "MemoryStore":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- items --------------------------------------------------------------
    def seen(self, url: str) -> bool:
        key = canonical_url_key(url)
        if not key:
            return False
        row = self._conn.execute(
            "SELECT 1 FROM items WHERE url_key = ? LIMIT 1", (key,)
        ).fetchone()
        return row is not None

    def save_item(
        self,
        result: SearchResult,
        judgement: Judgement,
        *,
        run_id: str,
        seen_at: str | None = None,
        force: bool = False,
    ) -> bool:
        """Store one judged result. Returns True when it was new."""

        key = canonical_url_key(result.url)
        if not key:
            return False
        if not force and self.seen(result.url):
            return False
        self._conn.execute(
            """
            INSERT INTO items (
                url_key, url, title, snippet, source_query, category, relevant,
                reason, key_point, company, seniority, location, salary, tags,
                quality_score, first_seen, run_id
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(url_key) DO UPDATE SET
                relevant = excluded.relevant,
                reason = excluded.reason,
                key_point = excluded.key_point,
                category = excluded.category,
                company = excluded.company,
                seniority = excluded.seniority,
                location = excluded.location,
                salary = excluded.salary,
                tags = excluded.tags,
                quality_score = excluded.quality_score
            """,
            (
                key,
                result.url,
                result.title,
                result.snippet,
                result.source_query,
                judgement.category,
                1 if judgement.relevant else 0,
                judgement.reason,
                judgement.key_point,
                judgement.company,
                judgement.seniority,
                judgement.location,
                judgement.salary,
                json.dumps(judgement.tags),
                judgement.quality_score,
                seen_at or local_now(),
                run_id,
            ),
        )
        self._conn.commit()
        return True

    def items_for_date(self, run_date: str, *, only_relevant: bool = True) -> list[sqlite3.Row]:
        sql = "SELECT * FROM items WHERE substr(first_seen, 1, 10) = ?"
        params: list[object] = [run_date]
        if only_relevant:
            sql += " AND relevant = 1"
        sql += " ORDER BY quality_score DESC, id ASC"
        return self._conn.execute(sql, params).fetchall()

    def item_count(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM items").fetchone()[0])

    # -- runs ---------------------------------------------------------------
    def record_run(self, stats: RunStats) -> None:
        self._conn.execute(
            """
            INSERT INTO runs (
                run_id, run_date, started_at, finished_at, status, queries,
                followup_queries, searches, found, duplicates, judged, relevant,
                new_items, llm_failures, prompt_tokens, completion_tokens,
                estimated_usd, duration_seconds, digest_path, notes
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(run_id) DO UPDATE SET
                finished_at = excluded.finished_at,
                status = excluded.status,
                relevant = excluded.relevant,
                new_items = excluded.new_items,
                llm_failures = excluded.llm_failures,
                prompt_tokens = excluded.prompt_tokens,
                completion_tokens = excluded.completion_tokens,
                estimated_usd = excluded.estimated_usd,
                duration_seconds = excluded.duration_seconds,
                digest_path = excluded.digest_path,
                notes = excluded.notes
            """,
            (
                stats.run_id,
                stats.run_date,
                stats.started_at,
                stats.finished_at,
                stats.status,
                json.dumps(stats.queries),
                json.dumps(stats.followup_queries),
                stats.searches,
                stats.found,
                stats.duplicates,
                stats.judged,
                stats.relevant,
                stats.new_items,
                stats.llm_failures,
                stats.prompt_tokens,
                stats.completion_tokens,
                stats.estimated_usd,
                stats.duration_seconds,
                stats.digest_path,
                json.dumps(stats.notes),
            ),
        )
        self._conn.commit()

    def recent_runs(self, limit: int = 10) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)
        ).fetchall()

    def latest_run(self) -> sqlite3.Row | None:
        rows = self.recent_runs(1)
        return rows[0] if rows else None

    def usage_totals(self, since: str | None = None) -> UsageTotals:
        sql = (
            "SELECT COUNT(*) AS runs, COALESCE(SUM(searches),0) AS searches, "
            "COALESCE(SUM(prompt_tokens),0) AS prompt_tokens, "
            "COALESCE(SUM(completion_tokens),0) AS completion_tokens, "
            "COALESCE(SUM(estimated_usd),0) AS estimated_usd FROM runs"
        )
        params: Iterable[object] = ()
        if since:
            sql += " WHERE run_date >= ?"
            params = (since,)
        row = self._conn.execute(sql, tuple(params)).fetchone()
        return UsageTotals(
            runs=int(row["runs"] or 0),
            searches=int(row["searches"] or 0),
            prompt_tokens=int(row["prompt_tokens"] or 0),
            completion_tokens=int(row["completion_tokens"] or 0),
            estimated_usd=float(row["estimated_usd"] or 0.0),
        )
