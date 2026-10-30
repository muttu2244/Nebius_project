"""Observation: run logs, metrics, and the free-credit gauge.

Nothing here calls a model. It turns what the run recorded into the numbers the
project plan asks to track daily (success, counts, credit use, duration) and
weekly (trend), plus a warning before free credits silently run out.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .config import Settings
from .memory import MemoryStore
from .models import RunStats

LOW_CREDIT_MESSAGE = "credits are below {pct:.0f}% remaining - plan the next step before they run out"


class RunLogger:
    """Append-only JSONL log: one line per run, easy to grep and to ship."""

    def __init__(self, logs_dir: Path) -> None:
        self.logs_dir = Path(logs_dir)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    @property
    def path(self) -> Path:
        return self.logs_dir / "runs.jsonl"

    def write(self, stats: RunStats, extra: dict[str, object] | None = None) -> Path:
        record = stats.model_dump(mode="json")
        if extra:
            record.update(extra)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=True) + "\n")
        return self.path

    def read_all(self) -> list[dict[str, object]]:
        if not self.path.exists():
            return []
        records: list[dict[str, object]] = []
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return records


@dataclass
class BudgetStatus:
    llm_credit_total: float
    llm_credit_spent: float
    llm_remaining: float
    llm_fraction_remaining: float
    search_credit_total: int
    search_credit_spent: int
    search_fraction_remaining: float
    warnings: list[str]

    @property
    def ok(self) -> bool:
        return not self.warnings


def check_budget(settings: Settings, memory: MemoryStore, *, since: str | None = None) -> BudgetStatus:
    """Estimate remaining free credits from our own recorded usage."""

    totals = memory.usage_totals(since=since)
    llm_spent = totals.prompt_tokens + totals.completion_tokens
    llm_usd = (llm_spent / 1_000_000) * settings.nebius_usd_per_million_tokens
    llm_total = max(settings.nebius_credit_usd, 0.01)
    llm_fraction = max(0.0, min(1.0, (llm_total - llm_usd) / llm_total))

    search_total = max(settings.tavily_credit_total, 1)
    search_spent = totals.searches * settings.tavily_credits_per_search
    search_fraction = max(0.0, min(1.0, (search_total - search_spent) / search_total))

    warnings: list[str] = []
    if llm_fraction <= settings.low_credit_fraction:
        warnings.append("Token Factory " + LOW_CREDIT_MESSAGE.format(pct=llm_fraction * 100))
    if search_fraction <= settings.low_credit_fraction:
        warnings.append("Tavily " + LOW_CREDIT_MESSAGE.format(pct=search_fraction * 100))

    return BudgetStatus(
        llm_credit_total=llm_total,
        llm_credit_spent=round(llm_usd, 4),
        llm_remaining=round(llm_total - llm_usd, 4),
        llm_fraction_remaining=round(llm_fraction, 4),
        search_credit_total=search_total,
        search_credit_spent=search_spent,
        search_fraction_remaining=round(search_fraction, 4),
        warnings=warnings,
    )


def format_stats_table(rows: list[dict[str, object]], limit: int = 14) -> str:
    """Human-readable run history for the terminal."""

    header = f"{'date':<12}{'status':<9}{'found':>6}{'rel':>5}{'new':>5}{'tok':>8}{'usd':>9}{'sec':>7}"
    lines = [header, "-" * len(header)]
    for row in rows[:limit]:
        tokens = int(row.get("prompt_tokens") or 0) + int(row.get("completion_tokens") or 0)
        lines.append(
            f"{str(row.get('run_date')):<12}"
            f"{str(row.get('status')):<9}"
            f"{int(row.get('found') or 0):>6}"
            f"{int(row.get('relevant') or 0):>5}"
            f"{int(row.get('new_items') or 0):>5}"
            f"{tokens:>8}"
            f"{float(row.get('estimated_usd') or 0):>9.4f}"
            f"{float(row.get('duration_seconds') or 0):>7.1f}"
        )
    if len(rows) == 0:
        lines.append("(no runs recorded yet)")
    return "\n".join(lines)
