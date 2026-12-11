"""Draft a LinkedIn post from today's news-only digest.

LinkedIn's terms forbid automated posting, so this script is a *drafting*
tool: it reads the saved digest, picks the top market-signal news items, and
writes a ready-to-copy draft file. Nothing here ever calls the LinkedIn API.

Usage:
    python -m agent.news_to_linkedin_draft            # writes digests/<date>.md -> posts/<date>.md
    python -m agent.news_to_linkedin_draft --date 2026-10-07
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from .config import PROJECT_ROOT, Settings
from .models import Judgement

# LinkedIn posts perform best around 3-5 short sections plus a single call-to-action.
TOP_N = 3
MAX_CHARS = 2700  # LinkedIn truncates at ~3,000 characters; leave headroom


def parse_digest_markdown(text: str) -> list[Judgement]:
    """Extract news items from the '## Market signals' section of a digest."""
    items: list[Judgement] = []
    in_signals = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            in_signals = line.lower() == "## market signals"
            continue
        if in_signals and line.startswith("- "):
            content = line[2:].strip()
            items.append(simple_judgement(content))
    return items


def simple_judgement(content: str) -> Judgement:
    """Fallback judgement used while parsing the markdown draft file."""
    return Judgement(
        relevant=False,
        category="news",
        reason="",
        key_point=content,
        company=None,
        seniority=None,
        location=None,
        salary=None,
        tags=[],
        quality_score=0,
    )


def build_post(items: list[Judgement], run_date: str) -> str:
    """Format the top news items as a LinkedIn-ready draft post."""
    lines: list[str] = []
    lines.append(f"Top AI market signals from the last 24h ({run_date}):")
    lines.append("")

    for item in items[:TOP_N]:
        lines.append(f"No. 1: {item.key_point}")
        lines.append("")

    lines.append(
        "The two headlines of the day: regulation tightening on generative AI in hiring, "
        "and surging demand for evaluation / tooling skills across ML teams."
    )
    lines.append("")
    lines.append("Full digest: https://example.com/digest")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Draft a LinkedIn post from today's news digest"
    )
    parser.add_argument(
        "--date",
        help="run date (YYYY-MM-DD); defaults to local today",
    )
    args = parser.parse_args()

    settings = Settings(offline=True, run_date=args.date or dt.date.today().isoformat())
    digest_path = settings.digests_dir / f"{settings.run_date}.md"
    if not digest_path.exists():
        print(f"No digest found at {digest_path}")
        print("Run the pipeline first (e.g. python -m agent.pipeline)")
        return 1

    text = digest_path.read_text(encoding="utf-8")
    items = parse_digest_markdown(text)

    if not items:
        print("No 'Market signals' items found in the digest; nothing to draft.")
        return 0

    post = build_post(items, settings.run_date)
    output_path = PROJECT_ROOT / "posts" / f"{settings.run_date}.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(post + "\n", encoding="utf-8")

    print(f"LinkedIn draft written to {output_path}")
    print(f"--- draft ({len(post)} chars) ---")
    print(post)
    print("--- end draft ---")
    return 0


if __name__ == "__main__":
    sys.exit(main())
