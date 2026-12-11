"""Command-line entry point.

    python -m agent check            # test each tool alone (plan Step 2)
    python -m agent run              # full pipeline once
    python -m agent run --offline    # full pipeline, no credentials needed
    python -m agent stats            # run history + credit gauge
    python -m agent show             # print today's digest
"""

from __future__ import annotations

import argparse
import sys

from .config import Settings, load_settings
from .llm import LLMError, NebiusLLM
from .memory import MemoryStore
from .models import SearchResult
from .offline import FakeLLM, FakeSearchClient
from .observability import RunLogger, check_budget, format_stats_table
from .pipeline import run_pipeline
from .search import SearchError, TavilySearchClient

OK = "[ok]"
WARN = "[warn]"
FAIL = "[fail]"


def _print_settings(settings: Settings, mode: str) -> None:
    print(f"mode           : {mode}")
    print(f"date           : {settings.run_date}")
    print(f"model          : {settings.nebius_model}")
    print(f"job queries    : {len(settings.job_queries)}")
    print(f"news queries   : {len(settings.news_queries)}")
    print(f"database       : {settings.db_path}")
    print(f"digests        : {settings.digests_dir}")
    print(f"tavily key     : {'set' if settings.tavily_api_key else 'missing'}")
    print(f"nebius key     : {'set' if settings.nebius_api_key else 'missing'}")
    whatsapp_ready = bool(
        settings.whatsapp_phone_number
        and settings.whatsapp_phone_number_id
        and settings.whatsapp_access_token
    )
    print(f"whatsapp       : {'ready' if whatsapp_ready else 'incomplete'}")


def cmd_check(settings: Settings, *, force_offline: bool = False) -> int:
    """Test each tool independently (plan Step 2).

    Unlike a live ``run`` -- which stays fully offline unless BOTH keys are
    present -- a missing key only fakes that one tool, so a Nebius-only setup
    still tests the model for real. ``force_offline`` (CLI: ``--offline``)
    tests the fakes on purpose and never touches the network.
    """

    search_live = not force_offline and bool(settings.tavily_api_key)
    llm_live = not force_offline and bool(settings.nebius_api_key)
    if force_offline:
        mode = "OFFLINE (--offline: fake search + fake model)"
    elif search_live and llm_live:
        mode = "LIVE (Tavily + Token Factory)"
    elif llm_live:
        mode = "PARTIAL (live Token Factory, fake search: no TAVILY_API_KEY)"
    elif search_live:
        mode = "PARTIAL (live Tavily, fake model: no NEBIUS_API_KEY)"
    else:
        mode = "NO KEYS (fakes only - nothing live is being tested)"

    print("== configuration ==")
    _print_settings(settings, mode)
    print()
    print("== tool checks ==")

    search = (
        TavilySearchClient(
            settings.tavily_api_key or "", timeout=settings.http_timeout_seconds
        )
        if search_live
        else FakeSearchClient(settings)
    )
    llm = NebiusLLM(settings) if llm_live else FakeLLM(settings)
    failures = 0

    try:
        results = search.search("Staff Machine Learning Engineer job", 3)
        label = "(live Tavily)" if search_live else "(fake)"
        print(f"{OK} search {label}: {len(results)} result(s)")
        for result in results[:1]:
            print(f"      e.g. {result.title[:70]}")
    except SearchError as exc:
        failures += 1
        print(f"{FAIL} search: {exc}")

    probe = SearchResult(
        title="Staff Machine Learning Engineer (remote)",
        url="https://example.com/probe",
        snippet="Staff ML engineer, LLM platform, remote, MLOps.",
        source_query="probe",
    )
    try:
        judgement = llm.judge(probe)
        label = f"(live {settings.nebius_model})" if llm_live else "(fake)"
        print(
            f"{OK} model {label}: relevant={judgement.relevant} "
            f"score={judgement.quality_score} reason={judgement.reason[:60]}"
        )
    except LLMError as exc:
        failures += 1
        print(f"{FAIL} model: {exc}")

    memory = MemoryStore(settings.db_path)
    try:
        budget = check_budget(settings, memory)
        print()
        print("== credit gauge ==")
        print(
            f"Token Factory : ${budget.llm_credit_spent:.4f} of ${budget.llm_credit_total:.2f} "
            f"({budget.llm_fraction_remaining * 100:.1f}% remaining)"
        )
        print(
            f"Tavily        : {budget.search_credit_spent} of {budget.search_credit_total} "
            f"credits ({budget.search_fraction_remaining * 100:.1f}% remaining)"
        )
        for warning in budget.warnings:
            print(f"{WARN} {warning}")
    finally:
        memory.close()

    print()
    if failures:
        print(f"{FAIL} {failures} tool check(s) failed - fix these before trusting a live run.")
        return 1
    if not search_live and not llm_live:
        if force_offline:
            print(f"{OK} fakes answered as expected. No live calls were made.")
            return 0
        print(
            f"{FAIL} no credentials found - set NEBIUS_API_KEY / TAVILY_API_KEY, "
            "or pass --offline to test the fakes."
        )
        return 1
    missing = [
        name
        for name, live in (("TAVILY_API_KEY", search_live), ("NEBIUS_API_KEY", llm_live))
        if not live
    ]
    if missing:
        print(f"{OK} live tool(s) responded; faked (not tested): {', '.join(missing)}")
        print(f"{WARN} a live `run` needs both keys - it would start in offline mode.")
        return 0
    print(f"{OK} both tools responded. Ready to run the pipeline.")
    return 0


def cmd_run(settings: Settings, *, dry_run: bool) -> int:
    result = run_pipeline(settings, dry_run=dry_run)
    stats = result.stats

    print("== run summary ==")
    print(f"status         : {stats.status}")
    print(f"run id         : {stats.run_id}")
    print(
        f"results        : found {stats.found}, duplicates {stats.duplicates}, "
        f"judged {stats.judged}, relevant {stats.relevant}, new {stats.new_items}"
    )
    print(f"searches       : {stats.searches} (+ {len(stats.followup_queries)} follow-up queries)")
    print(
        f"tokens         : {stats.total_tokens} (~${stats.estimated_usd:.4f})"
        if stats.total_tokens
        else "tokens         : n/a in offline mode (no billed inference)"
    )
    print(f"duration       : {stats.duration_seconds:.1f}s")
    if result.markdown_path:
        print(f"markdown       : {result.markdown_path}")
        print(f"html           : {result.html_path}")
    if dry_run:
        print("dry run        : nothing written")
    for warning in result.warnings:
        print(f"{WARN} {warning}")
    for note in stats.notes:
        print(f"note           : {note}")
    print()
    print("== digest ==")
    print(result.narrative or "(empty)")

    if stats.status == "failed":
        print()
        print(f"{FAIL} run failed - nothing was written to the digest set.")
        return 2
    return 0


def cmd_stats(settings: Settings, *, limit: int) -> int:
    settings.ensure_directories()
    memory = MemoryStore(settings.db_path)
    try:
        rows = [dict(row) for row in memory.recent_runs(limit)]
        print("== recent runs ==")
        print(format_stats_table(rows, limit=limit))
        print()
        print("== credit gauge ==")
        budget = check_budget(settings, memory)
        print(
            f"Token Factory : ${budget.llm_credit_spent:.4f} of ${budget.llm_credit_total:.2f} "
            f"({budget.llm_fraction_remaining * 100:.1f}% remaining)"
        )
        print(
            f"Tavily        : {budget.search_credit_spent} of {budget.search_credit_total} "
            f"credits ({budget.search_fraction_remaining * 100:.1f}% remaining)"
        )
        print(f"items stored  : {memory.item_count()}")
        for warning in budget.warnings:
            print(f"{WARN} {warning}")
    finally:
        memory.close()

    log_path = RunLogger(settings.logs_dir).path
    print(f"jsonl log     : {log_path}")
    return 0


def cmd_show(settings: Settings) -> int:
    path = settings.digests_dir / f"{settings.run_date}.md"
    if not path.exists():
        print(f"{WARN} no digest for {settings.run_date} at {path}")
        return 1
    print(path.read_text(encoding="utf-8"))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agent",
        description="AI Job & Market Intelligence Agent (Nebius + Tavily + LangChain).",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="force the credential-free fake search + fake model path",
    )
    parser.add_argument("--date", default=None, help="run date to use (YYYY-MM-DD)")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run the full pipeline once")
    run.add_argument("--dry-run", action="store_true", help="do everything except write files")

    sub.add_parser("check", help="test search and model independently (plan Step 2)")

    stats = sub.add_parser("stats", help="show run history and the credit gauge")
    stats.add_argument("--limit", type=int, default=14)

    sub.add_parser("show", help="print today's digest")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = load_settings(offline=True if args.offline else None, run_date=args.date)

    if args.command == "check":
        return cmd_check(settings, force_offline=bool(args.offline))
    if args.command == "run":
        return cmd_run(settings, dry_run=getattr(args, "dry_run", False))
    if args.command == "stats":
        return cmd_stats(settings, limit=getattr(args, "limit", 14))
    if args.command == "show":
        return cmd_show(settings)
    print(f"{FAIL} unknown command: {args.command}")
    return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
