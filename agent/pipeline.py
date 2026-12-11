"""The assembly line: search -> think -> remember -> summarize -> deliver.

One call to :func:`run_pipeline` does the whole job. Failure modes are handled
deliberately so a bad day produces a small useful digest (or a clear "nothing
found") instead of a crash and lost data.
"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings
from .deliver import (
    compact_digest_text,
    deliver_digest,
    post_webhook,
    send_failure_alert,
    to_whatsapp_style,
    write_digest_files,
)
from .llm import LLMClient, LLMError, NebiusLLM
from .memory import MemoryStore, canonical_url_key
from .models import FollowUpPlan, Judgement, RunStats, SearchResult, utc_now
from .observability import BudgetStatus, RunLogger, check_budget
from .offline import FakeLLM, FakeSearchClient
from .search import SearchClient, SearchError, TavilySearchClient
from .summarize import EMPTY_DIGEST_NOTE, build_digest_html, build_digest_markdown

MAX_FOLLOWUP_QUERIES = 2


@dataclass
class Screened:
    """A search result and the model's verdict on it, kept together."""

    result: SearchResult
    judgement: Judgement


@dataclass
class PipelineResult:
    stats: RunStats
    items: list[Judgement] = field(default_factory=list)
    narrative: str = ""
    warnings: list[str] = field(default_factory=list)
    markdown_path: Path | None = None
    html_path: Path | None = None
    budget: BudgetStatus | None = None
    offline: bool = False

    @property
    def ok(self) -> bool:
        return self.stats.status in {"ok", "empty"}


def build_clients(settings: Settings) -> tuple[SearchClient, LLMClient, bool]:
    """Return ``(search, llm, offline)``, falling back to fakes when unconfigured."""

    if settings.offline or not settings.live_search_ready or not settings.live_llm_ready:
        return FakeSearchClient(settings), FakeLLM(settings), True
    return (
        TavilySearchClient(settings.tavily_api_key or "", timeout=settings.http_timeout_seconds),
        NebiusLLM(settings),
        False,
    )


def row_to_judgement(row: sqlite3.Row) -> Judgement:
    tags = row["tags"]
    try:
        tags = json.loads(tags) if tags else []
    except (TypeError, json.JSONDecodeError):
        tags = []
    return Judgement(
        relevant=bool(row["relevant"]),
        category=row["category"] or "other",
        reason=row["reason"] or "",
        key_point=row["key_point"] or "",
        company=row["company"],
        seniority=row["seniority"],
        location=row["location"],
        salary=row["salary"],
        tags=tags,
        quality_score=int(row["quality_score"] or 0),
    )


def _collect(
    *,
    settings: Settings,
    search: SearchClient,
    llm: LLMClient,
    queries: list[str],
    stats: RunStats,
    seen_urls: set[str],
    screened: list[Screened],
    known: Callable[[str], bool] | None = None,
) -> list[Screened]:
    """Search each query and screen every unseen result. Returns the fresh items.

    ``known`` is the long-term memory check: anything already judged on a
    previous day is skipped *before* the model is called, which is what keeps a
    re-run cheap and the agent from repeating itself.
    """

    fresh: list[Screened] = []
    skipped_known = 0
    for query in queries:
        if stats.found >= settings.max_results_per_run:
            stats.notes.append(
                f"stopped searching early: reached MAX_RESULTS_PER_RUN={settings.max_results_per_run}"
            )
            break
        try:
            results = search.search(query, settings.results_per_query)
            stats.searches += 1
        except SearchError as exc:
            stats.notes.append(f"search failed: {exc}")
            continue
        except Exception as exc:  # noqa: BLE001 - a provider bug must not lose the run
            stats.notes.append(f"search errored ({type(exc).__name__}): {exc}")
            continue

        for result in results:
            stats.found += 1
            key = canonical_url_key(result.url)
            if not key or key in seen_urls:
                stats.duplicates += 1
                continue
            seen_urls.add(key)
            if known is not None and known(result.url):
                stats.duplicates += 1
                skipped_known += 1
                continue
            judgement = _judge_one(llm, result, stats)
            if judgement is None:
                continue
            item = Screened(result=result, judgement=judgement)
            stats.judged += 1
            if judgement.relevant:
                stats.relevant += 1
            screened.append(item)
            fresh.append(item)

    if skipped_known:
        stats.notes.append(
            f"skipped {skipped_known} already-known result(s) before calling the model "
            "(duplicate detection)"
        )
    return fresh


def _judge_one(llm: LLMClient, result: SearchResult, stats: RunStats) -> Judgement | None:
    try:
        return llm.judge(result)
    except LLMError as exc:
        stats.llm_failures += 1
        stats.notes.append(f"model failed on one result: {exc}")
    except Exception as exc:  # noqa: BLE001
        stats.llm_failures += 1
        stats.notes.append(f"model errored on one result ({type(exc).__name__}): {exc}")
    return None


def _plan_followups(
    llm: LLMClient, fresh: list[Screened], already_asked: list[str], stats: RunStats
) -> FollowUpPlan | None:
    findings = [item.judgement for item in fresh]
    try:
        return llm.plan_followups(findings, already_asked, MAX_FOLLOWUP_QUERIES)
    except LLMError as exc:
        stats.notes.append(f"follow-up planning skipped: {exc}")
    except Exception as exc:  # noqa: BLE001
        stats.notes.append(f"follow-up planning errored ({type(exc).__name__}): {exc}")
    return None


def _summarize(llm: LLMClient, items: list[Judgement], stats: RunStats) -> str:
    try:
        return llm.summarize(items, stats.run_date)
    except LLMError as exc:
        stats.llm_failures += 1
        stats.notes.append(f"digest narrative fell back to a plain list: {exc}")
    except Exception as exc:  # noqa: BLE001
        stats.llm_failures += 1
        stats.notes.append(f"digest narrative errored ({type(exc).__name__}): {exc}")
    fallback = "\n".join(
        f"- {item.company or item.seniority or 'Listing'}: {item.key_point or item.reason}"
        for item in items[:8]
    )
    return fallback or EMPTY_DIGEST_NOTE


def _apply_usage(stats: RunStats, llm: LLMClient, settings: Settings) -> None:
    usage = getattr(llm, "usage", None)
    if usage is None:
        return
    stats.prompt_tokens = int(getattr(usage, "prompt_tokens", 0))
    stats.completion_tokens = int(getattr(usage, "completion_tokens", 0))
    stats.estimated_usd = round(
        stats.total_tokens / 1_000_000 * settings.nebius_usd_per_million_tokens, 6
    )


def _alert(settings: Settings, stats: RunStats) -> None:
    if not settings.deliver_webhook_url:
        return
    send_failure_alert(
        settings,
        f"run {stats.run_id} finished with status={stats.status}",
        "\n".join(stats.notes) or "no further detail",
    )


def run_pipeline(
    settings: Settings,
    *,
    search: SearchClient | None = None,
    llm: LLMClient | None = None,
    memory: MemoryStore | None = None,
    logger: RunLogger | None = None,
    dry_run: bool = False,
) -> PipelineResult:
    """Run one full pass of the agent and persist everything it learned."""

    started = time.monotonic()
    settings.ensure_directories()
    memory = memory if memory is not None else MemoryStore(settings.db_path)
    logger = logger or RunLogger(settings.logs_dir)

    offline = settings.offline
    if search is None or llm is None:
        search, llm, offline = build_clients(settings)

    stats = RunStats(
        run_id=uuid.uuid4().hex[:12],
        run_date=settings.run_date,
        started_at=utc_now(),
    )
    screened: list[Screened] = []
    narrative = ""
    markdown = ""
    html = ""
    markdown_path: Path | None = None

    try:
        # -- station 1 + 2: search and think, with the model steering ----------
        seen_urls: set[str] = set()
        already_asked: list[str] = list(settings.all_queries)
        pending = list(settings.all_queries)
        known = memory.seen  # long-term memory check: skip results already judged
        for round_index in range(settings.max_followup_rounds + 1):
            if not pending:
                break
            # Tech/business news queries are handled by search_news(), which
            # returns richer results for those specific queries.
            fresh = []
            stats.searches += len(pending)
            for query in pending:
                if query in settings.tech_business_news_queries:
                    results = search.search_news(query, settings.results_per_query)
                else:
                    results = search.search(query, settings.results_per_query)
                fresh.extend(results)
            skipped_known = 0
            for result in fresh:
                stats.found += 1
                key = canonical_url_key(result.url)
                if not key or key in seen_urls:
                    stats.duplicates += 1
                    continue
                seen_urls.add(key)
                if known is not None and known(result.url):
                    stats.duplicates += 1
                    skipped_known += 1
                    continue
                judgement = _judge_one(llm, result, stats)
                if judgement is None:
                    continue
                item = Screened(result=result, judgement=judgement)
                stats.judged += 1
                if judgement.relevant:
                    stats.relevant += 1
                screened.append(item)
            if not screened:
                stats.notes.append("no fresh results from any query; stopping the search loop")
                break
            if round_index >= settings.max_followup_rounds:
                break
            plan = _plan_followups(llm, screened, already_asked, stats)
            if plan is None or plan.done or not plan.queries:
                break
            pending = [q for q in plan.queries if q not in already_asked]
            if not pending:
                break
            already_asked.extend(pending)
            stats.followup_queries.extend(pending)
            stats.notes.append(f"agent chose a follow-up search round: {plan.rationale}")
        stats.queries = list(settings.all_queries)

        # -- station 3: remember (dedupe across days happens here) -------------
        for item in screened:
            inserted = memory.save_item(
                item.result, item.judgement, run_id=stats.run_id
            )
            if inserted and item.judgement.relevant:
                stats.new_items += 1

        # -- status decision ---------------------------------------------------
        if stats.judged == 0 and stats.llm_failures:
            stats.status = "failed"
        elif stats.found == 0:
            stats.status = "empty"
        elif stats.llm_failures:
            stats.status = "partial"
        else:
            stats.status = "ok"

        # -- station 4: summarize ----------------------------------------------
        digest_items = [
            row_to_judgement(row) for row in memory.items_for_date(stats.run_date)
        ]
        if digest_items:
            narrative = _summarize(llm, digest_items, stats)
        else:
            narrative = EMPTY_DIGEST_NOTE
            if stats.status == "ok":
                stats.status = "empty"

        if stats.llm_failures and stats.status == "ok":
            # The digest narrative or one result was lost: the day is usable, not clean.
            stats.status = "partial"

        markdown = build_digest_markdown(digest_items, narrative, stats)
        html = build_digest_html(markdown, stats)
        if not dry_run:
            markdown_path, html_path = write_digest_files(
                markdown, html, settings, run_date=stats.run_date
            )
            stats.digest_path = str(markdown_path) if markdown_path else None
            # Delivery: WhatsApp bot message, threaded reply, or generic webhook.
            # The digest file is written either way; only the messenger changes.
            if settings.deliver_webhook_url or settings.whatsapp_phone_number:
                result = deliver_digest(settings, markdown)
                stats.notes.append(f"delivery: {result.webhook_status}")
                if result.errors:
                    stats.notes.extend(result.errors)
    except Exception as exc:  # noqa: BLE001 - never lose the run record
        stats.status = "failed"
        stats.notes.append(f"unhandled error ({type(exc).__name__}): {exc}")

    stats.finished_at = utc_now()
    stats.duration_seconds = round(time.monotonic() - started, 2)
    _apply_usage(stats, llm, settings)
    if stats.status == "failed":
        _alert(settings, stats)

    memory.record_run(stats)
    logger.write(stats)

    budget = check_budget(settings, memory)
    if budget.warnings and settings.deliver_webhook_url and not dry_run:
        post_webhook(
            settings.deliver_webhook_url,
            "[ai-job-agent] free-credit warning\n\n" + "\n".join(budget.warnings),
            timeout=settings.http_timeout_seconds,
        )

    items = [row_to_judgement(row) for row in memory.items_for_date(stats.run_date)]
    return PipelineResult(
        stats=stats,
        items=items,
        narrative=narrative,
        warnings=budget.warnings,
        markdown_path=markdown_path,
        html_path=markdown_path.with_suffix(".html") if markdown_path else None,
        budget=budget,
        offline=offline,
    )
