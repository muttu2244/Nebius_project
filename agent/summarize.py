"""Turn the day's judged items into a readable digest (Markdown + HTML).

The narrative comes from the LLM; the structure (sections, links, metrics) is
built deterministically here so a confusing model answer can never break the
digest.
"""

from __future__ import annotations

import html
from datetime import date

from .models import Judgement, RunStats

EMPTY_DIGEST_NOTE = "Nothing worth your time today."


def _group(items: list[Judgement], category: str) -> list[Judgement]:
    return [item for item in items if item.category == category]


def _truncate(text: str, limit: int = 110) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _bullet(item: Judgement) -> str:
    """Jobs read like a shortlist entry; news reads like a headline."""

    if item.category == "job":
        label = item.company or item.seniority or "Role"
        extras = [part for part in (item.seniority, item.location, item.salary) if part]
        suffix = f" ({', '.join(extras)})" if extras else ""
        detail = _truncate(item.key_point or item.reason, 90)
        return f"- **{label}**{suffix} -- {detail}"
    headline = _truncate(item.key_point or item.reason or item.reason, 140)
    return f"- **{headline}**"


def build_digest_markdown(
    items: list[Judgement],
    narrative: str,
    stats: RunStats,
) -> str:
    lines = [f"# AI Job & Market Digest - {stats.run_date}", ""]
    lines.append(narrative.strip() or EMPTY_DIGEST_NOTE)
    lines.append("")
    lines.append(
        f"_Found {stats.found}, judged {stats.judged}, relevant {stats.relevant}, "
        f"new {stats.new_items} | {stats.searches} searches | "
        f"{stats.total_tokens} tokens (~${stats.estimated_usd:.4f}) | "
        f"{stats.duration_seconds:.1f}s_"
    )
    lines.append("")

    jobs = _group(items, "job")
    news = _group(items, "news")
    other = _group(items, "other")

    if jobs:
        lines.append("## Roles worth a look")
        lines.append("")
        for item in jobs:
            lines.append(_bullet(item))
        lines.append("")
    if news:
        lines.append("## Market signals")
        lines.append("")
        for item in news:
            lines.append(_bullet(item))
        lines.append("")
    if other:
        lines.append("## Also noted")
        lines.append("")
        for item in other:
            lines.append(_bullet(item))
        lines.append("")

    if stats.notes:
        lines.append("## Run notes")
        lines.append("")
        lines.extend(f"- {note}" for note in stats.notes)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_digest_html(markdown: str, stats: RunStats, title: str | None = None) -> str:
    """A dependency-free HTML rendering of the digest so it opens in a browser."""

    body: list[str] = []
    list_open = False
    for raw in markdown.splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            if list_open:
                body.append("</ul>")
                list_open = False
            body.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("# "):
            continue
        elif line.startswith("- "):
            if not list_open:
                body.append("<ul>")
                list_open = True
            body.append(f"<li>{_inline(line[2:])}</li>")
        elif not line:
            if list_open:
                body.append("</ul>")
                list_open = False
        elif line.startswith("_") and line.endswith("_"):
            body.append(f'<p class="meta">{html.escape(line.strip("_"))}</p>')
        else:
            body.append(f"<p>{_inline(line)}</p>")
    if list_open:
        body.append("</ul>")

    heading = html.escape(title or f"AI Job & Market Digest - {stats.run_date}")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{heading}</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{ font: 16px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         max-width: 46rem; margin: 3rem auto; padding: 0 1.25rem; }}
  h1 {{ font-size: 1.6rem; margin-bottom: .25rem; }}
  h2 {{ font-size: 1.1rem; margin-top: 2rem; border-bottom: 1px solid #8883; padding-bottom: .25rem; }}
  ul {{ padding-left: 1.25rem; }}
  li {{ margin: .4rem 0; }}
  .meta {{ color: #6b7280; font-size: .85rem; }}
</style>
</head>
<body>
<h1>{heading}</h1>
{chr(10).join(body)}
</body>
</html>
"""


def _inline(text: str) -> str:
    escaped = html.escape(text)
    parts = escaped.split("**")
    out = []
    for index, part in enumerate(parts):
        out.append(f"<strong>{part}</strong>" if index % 2 else part)
    return "".join(out)


def suggest_digest_name(run_date: str | None = None) -> str:
    return f"{run_date or date.today().isoformat()}.md"
