"""Typed data structures shared across the pipeline.

These are pydantic models so the LLM can be asked for structured output that is
validated before we trust it.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["job", "news", "other"]


def utc_now() -> str:
    """Absolute instant, for run start/finish timestamps and the run log."""

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def local_now() -> str:
    """Local wall-clock instant, carrying its UTC offset.

    Findings are stamped with this so ``first_seen`` and ``run_date`` always
    agree on which calendar day a result belongs to. Stamping them with UTC
    instead silently empties a digest for anyone running the agent in the early
    morning of a time zone ahead of UTC.
    """

    return datetime.now().astimezone().isoformat(timespec="seconds")


def local_today() -> str:
    """Today's calendar date in the machine's local time zone."""

    return datetime.now().astimezone().date().isoformat()


class SearchResult(BaseModel):
    """One raw hit from the web search tool, before the LLM looks at it."""

    title: str = ""
    url: str = ""
    snippet: str = ""
    source_query: str = ""
    score: float = 0.0
    published_date: str | None = None

    def as_prompt_text(self) -> str:
        bits = [f"Title: {self.title}", f"URL: {self.url}"]
        if self.published_date:
            bits.append(f"Published: {self.published_date}")
        bits.append(f"Content: {self.snippet[:1500]}")
        return "\n".join(bits)


class Judgement(BaseModel):
    """The LLM's verdict on one search result."""

    relevant: bool = Field(description="True only if this is genuinely useful for the candidate.")
    category: Category = Field(default="other", description="job, news, or other.")
    reason: str = Field(default="", description="One sentence explaining the decision.")
    key_point: str = Field(default="", description="The single most useful takeaway, one line.")
    company: str | None = Field(default=None, description="Hiring company, if it is a job posting.")
    seniority: str | None = Field(default=None, description="e.g. Staff, Principal, Lead, Architect.")
    location: str | None = Field(default=None, description="Location or 'Remote'.")
    salary: str | None = Field(default=None, description="Salary range if stated.")
    tags: list[str] = Field(default_factory=list, description="Up to 5 short topic tags.")
    quality_score: int = Field(default=0, ge=0, le=10, description="0-10 usefulness to this candidate.")


class FollowUpPlan(BaseModel):
    """The agent's decision about whether to search again before summarising."""

    done: bool = Field(default=True, description="True when no further searching is useful.")
    queries: list[str] = Field(default_factory=list, description="Follow-up search queries, max 2.")
    rationale: str = Field(default="", description="Why these queries were chosen.")


class RunStats(BaseModel):
    """Everything we want to know about a single run afterwards."""

    run_id: str = ""
    run_date: str = ""
    started_at: str = Field(default_factory=utc_now)
    finished_at: str | None = None
    status: Literal["ok", "empty", "partial", "failed"] = "ok"
    queries: list[str] = Field(default_factory=list)
    followup_queries: list[str] = Field(default_factory=list)
    searches: int = 0
    found: int = 0
    duplicates: int = 0
    judged: int = 0
    relevant: int = 0
    new_items: int = 0
    llm_failures: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_usd: float = 0.0
    duration_seconds: float = 0.0
    digest_path: str | None = None
    notes: list[str] = Field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens
