"""Offline, credential-free doubles for the two external tools.

They exist for three reasons:

1. Tests must be deterministic and must never hit the network.
2. ``python -m agent run --offline`` is a demo you can show even with no keys.
3. It forces the pipeline to depend on interfaces, not on vendors -- the same
   discipline the project plan's Step 2 ("test each tool alone") asks for.
"""

from __future__ import annotations

import hashlib
import re

from .config import Settings
from .models import FollowUpPlan, Judgement, SearchResult

SENIOR_MARKERS = ("staff", "principal", "lead", "architect", "head of", "director")
AI_MARKERS = (
    "machine learning",
    "ml",
    "ai",
    "llm",
    "mlops",
    "genai",
    "data science",
    "platform",
    "inference",
)
JUNIOR_MARKERS = ("intern", "junior", "entry level", "graduate", "bootcamp", "course", "training")
PROMO_MARKERS = ("bootcamp", "course", "discount", "webinar", "certification", "sale")

# Whole-word matching matters: a substring test would call "training" AI ("ai")
# and "html" machine learning ("ml").
_AI_RE = re.compile(
    r"\b(" + "|".join(re.escape(marker) for marker in AI_MARKERS) + r")\b", re.IGNORECASE
)
_JUNIOR_RE = re.compile(
    r"\b(" + "|".join(re.escape(marker) for marker in JUNIOR_MARKERS) + r")\b", re.IGNORECASE
)
SENIOR_RE = re.compile(
    r"\b(" + "|".join(re.escape(marker) for marker in SENIOR_MARKERS) + r")", re.IGNORECASE
)
_PROMO_RE = re.compile(
    r"\b(" + "|".join(re.escape(marker) for marker in PROMO_MARKERS) + r")\b", re.IGNORECASE
)

COMPANIES = ("Northwind AI", "Contoso Labs", "Fabrikam ML", "Adventure Works AI")
_SALARY_RE = re.compile(r"EUR [\d,]+ - [\d,]+")


def _stable_index(text: str, buckets: int) -> int:
    digest = hashlib.md5(text.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % buckets


class FakeSearchClient:
    """Returns a stable, plausible result set derived from the query text."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.calls: list[str] = []

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        """Legacy search: returns 3 results per query for all query types."""

        self.calls.append(query)
        slug = "-".join(query.lower().split())[:60] or "query"
        bucket = _stable_index(query, len(COMPANIES))
        company = COMPANIES[bucket]
        low = 150_000 + 5_000 * bucket
        high = 190_000 + 5_000 * bucket
        candidates = [
            SearchResult(
                title=f"Staff Machine Learning Engineer - {query}",
                url=f"https://jobs.example.com/{slug}/staff-ml-engineer",
                snippet=(
                    f"{company} is hiring a Staff Machine Learning Engineer to lead the LLM "
                    f"inference platform. Remote (EU/US). Salary EUR {low:,} - {high:,}. "
                    "MLOps, Kubernetes, vector search, model serving at scale."
                ),
                source_query=query,
                score=0.95,
                published_date=None,
            ),
            SearchResult(
                title=f"AI hiring market update: {query}",
                url=f"https://news.example.com/{slug}/ai-hiring-trends",
                snippet=(
                    "Demand for senior AI engineers keeps rising in 2026 while junior hiring slows. "
                    "Median staff-level total compensation in the EU is up 9% year over year, and "
                    "companies increasingly list MLOps and evaluation skills as mandatory."
                ),
                source_query=query,
                score=0.84,
                published_date="2026-10-01",
            ),
            SearchResult(
                title=f"Junior developer bootcamp sale - {query}",
                url=f"https://ads.example.com/{slug}/bootcamp-sale",
                snippet=(
                    "Become a junior developer in 12 weeks with our coding bootcamp course. "
                    "Entry level, no experience needed. Limited discount offer."
                ),
                source_query=query,
                score=0.31,
                published_date=None,
            ),
        ]
        return candidates[: max(1, max_results)]

    def search_news(self, query: str, max_results: int) -> list[SearchResult]:
        """Specialized news/business search: broader, more results."""

        self.calls.append(query)
        slug = "-".join(query.lower().split())[:60] or "query"
        bucket = _stable_index(query, len(COMPANIES))
        company = COMPANIES[bucket]

        if "company launches" in query or "product" in query or "model" in query:
            return [
                SearchResult(
                    title=f"{company} launches new AI product for businesses: {query}",
                    url=f"https://news.example.com/{slug}/product-launch",
                    snippet=(
                        f"{company} is rolling out a new AI product aimed at enterprise customers. "
                        f"The platform adds agentic workflow automation, letting teams build, "
                        f"test and deploy AI agents without custom engineering. For businesses this "
                        f"means faster automation, lower operational cost and a shorter time-to-value."
                    ),
                    source_query=query,
                    score=0.9,
                    published_date="2026-10-02",
                ),
                SearchResult(
                    title=f"New model release: {query}",
                    url=f"https://news.example.com/{slug}/model-release",
                    snippet=(
                        f"An AI research lab has released a new frontier model with stronger "
                        f"reasoning and code generation. Early benchmarking shows a measurable "
                        f"improvement in agentic tasks such as multi-step planning, browsing and "
                        f"tool use. For enterprises this means more capable automation and "
                        f"fewer hand-offs between human and machine."
                    ),
                    source_query=query,
                    score=0.85,
                    published_date="2026-10-03",
                ),
                SearchResult(
                    title=f"{company} previews next-gen AI platform: {query}",
                    url=f"https://news.example.com/{slug}/platform-update",
                    snippet=(
                        f"{company} has previewed an updated AI platform focused on developer "
                        f"productivity and security. The release ships a richer plugin ecosystem "
                        f"and tighter compliance controls, so businesses can safely automate "
                        f"customer support and internal workflows."
                    ),
                    source_query=query,
                    score=0.82,
                    published_date="2026-10-04",
                ),
            ]
        elif "agent" in query or "workflow" in query:
            return [
                SearchResult(
                    title=f"{company} ships remote AI agents: {query}",
                    url=f"https://news.example.com/{slug}/opius-5.5",
                    snippet=(
                        f"{company} is rolling out remote AI agents for its subscription tiers. "
                        f"Enterprise customers get autonomous task execution across their stack, "
                        f"from ticket routing to data lookups, while staying inside existing "
                        f"security controls. The practical effect is leaner operations and "
                        f"24/7 coverage for routine work."
                    ),
                    source_query=query,
                    score=0.88,
                    published_date="2026-10-05",
                ),
                SearchResult(
                    title=f"Agentic workflow update: {query}",
                    url=f"https://news.example.com/{slug}/sonnet-5.5",
                    snippet=(
                        "The latest release adds persistent agent memory and cross-tool "
                        "orchestration, so AI agents can switch between SaaS apps without "
                        "manual hand-offs. Businesses that adopt it report shorter cycle times "
                        "and fewer integration points to maintain."
                    ),
                    source_query=query,
                    score=0.83,
                    published_date="2026-10-06",
                ),
                SearchResult(
                    title=f"{company} integrates AI agents into its workflow: {query}",
                    url=f"https://news.example.com/{slug}/agent-integration",
                    snippet=(
                        f"{company} has integrated AI agents into its workflow platform, letting "
                        f"teams automate document review, appointment scheduling and onboarding "
                        f"without writing custom code. Early customers report a measurable drop "
                        f"in manual hand-offs."
                    ),
                    source_query=query,
                    score=0.81,
                    published_date="2026-10-06",
                ),
            ]
        elif "regulation" in query or "compliance" in query:
            return [
                SearchResult(
                    title=f"New AI regulation update: {query}",
                    url=f"https://news.example.com/{slug}/regulation",
                    snippet=(
                        "A new set of rules on high-risk AI use takes effect, requiring "
                        "documentation, human oversight and transparency for hiring, credit "
                        "and customer-support tools. Firms that act early can turn compliance "
                        "into a trust advantage and avoid costly rework."
                    ),
                    source_query=query,
                    score=0.8,
                    published_date="2026-10-07",
                ),
            ]
        elif "funding" in query or "investment" in query:
            return [
                SearchResult(
                    title=f"AI startup funding round: {query}",
                    url=f"https://news.example.com/{slug}/funding",
                    snippet=(
                        "A late-stage funding round for applied AI startups signals strong "
                        "industrial demand. Investors are backing companies that ship real "
                        "workflow automation rather than chatbots, a signal that the market "
                        "is moving toward measurable ROI."
                    ),
                    source_query=query,
                    score=0.8,
                    published_date="2026-10-08",
                ),
            ]
        elif "toolkit" in query or "landscape" in query:
            return [
                SearchResult(
                    title=f"AI tooling landscape update: {query}",
                    url=f"https://news.example.com/{slug}/tooling",
                    snippet=(
                        "The ML toolchain is consolidating around a smaller set of agentic "
                        "frameworks and evaluation harnesses. Companies that standardize on "
                        "these core components cut integration cost and speed up rollout, "
                        "making tooling choices a strategic lever rather than a per-project "
                        "technical detail."
                    ),
                    source_query=query,
                    score=0.8,
                    published_date="2026-10-09",
                ),
            ]
        else:
            # Fall back to the legacy shape when the query doesn't match a known product news topic.
            return [
                SearchResult(
                    title=f"AI hiring market update: {query}",
                    url=f"https://news.example.com/{slug}/ai-hiring-trends",
                    snippet=(
                        "Demand for senior AI engineers keeps rising in 2026 while junior hiring slows. "
                        "Median staff-level total compensation in the EU is up 9% year over year, and "
                        "companies increasingly list MLOps and evaluation skills as mandatory."
                    ),
                    source_query=query,
                    score=0.84,
                    published_date="2026-10-01",
                ),
                SearchResult(
                    title=f"Junior developer bootcamp sale - {query}",
                    url=f"https://ads.example.com/{slug}/bootcamp-sale",
                    snippet=(
                        "Become a junior developer in 12 weeks with our coding bootcamp course. "
                        "Entry level, no experience needed. Limited discount offer."
                    ),
                    source_query=query,
                    score=0.31,
                    published_date=None,
                ),
            ]


class FakeLLM:
    """Keyword-and-heuristic stand-in with the same interface as NebiusLLM."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.calls: list[str] = []

    def _text(self, result: SearchResult) -> str:
        return f"{result.title} {result.snippet}".lower()

    def judge(self, result: SearchResult) -> Judgement:
        self.calls.append(f"judge:{result.url}")
        text = self._text(result)
        senior = bool(SENIOR_RE.search(text))
        ai = bool(_AI_RE.search(text))
        junior = bool(_JUNIOR_RE.search(text))
        promo = bool(_PROMO_RE.search(text))
        is_job = "jobs.example.com" in result.url or "is hiring a" in text
        is_news = "news.example.com" in result.url or "trend" in text
        category = "job" if is_job else "news" if is_news else "other"
        # Market commentary is relevant on its own; job posts must be senior and AI-flavoured.
        # Marketing material (bootcamps, courses, discounts) is never relevant.
        relevant = ai and not promo if is_news else (ai and senior and not junior and not promo)
        score = 0
        if relevant:
            score = 9 if category == "job" else 7
        elif ai:
            score = 4
        if relevant and category == "job":
            reason = "Senior AI/ML role matching the target level."
        elif relevant and category == "news":
            reason = "Market data on senior AI hiring and pay."
        elif relevant:
            reason = "Relevant senior AI/ML material."
        else:
            reason = "Junior/entry-level or promotional content, not a fit."
        return Judgement(
            relevant=relevant,
            category=category if relevant or ai else "other",
            reason=reason,
            key_point=(
                f"{result.title} ({'remote' if 'remote' in text else 'onsite/unspecified'})"
                if relevant
                else "Filtered out as not senior, not AI, or promotional."
            ),
            company=next((name for name in COMPANIES if name.lower() in text), None),
            seniority="Staff" if "staff" in text else ("Lead" if "lead" in text else None),
            location="Remote" if "remote" in text else None,
            salary=(_SALARY_RE.search(result.snippet).group(0) if _SALARY_RE.search(result.snippet) else None),
            tags=["ml", "llm", "platform"] if relevant else [],
            quality_score=score,
        )

    def plan_followups(
        self, findings: list[Judgement], already_asked: list[str], max_queries: int
    ) -> FollowUpPlan:
        self.calls.append("plan_followups")
        useful = [item for item in findings if item.relevant]
        if useful or not findings:
            return FollowUpPlan(done=True, queries=[], rationale="Coverage already sufficient.")
        query = "AI Solutions Architect job opening"
        if query in already_asked:
            return FollowUpPlan(done=True, queries=[], rationale="No new query available.")
        return FollowUpPlan(
            done=False,
            queries=[query][:max_queries],
            rationale="Nothing senior or AI-specific surfaced yet; widening the search once.",
        )

    def summarize(self, items: list[Judgement], run_date: str) -> str:
        self.calls.append("summarize")
        if not items:
            return "Nothing worth your time today."
        lines: list[str] = []
        jobs = [item for item in items if item.category == "job"]
        news = [item for item in items if item.category == "news"]
        for item in jobs[:3]:
            bits = [part for part in (item.seniority, item.location, item.salary) if part]
            suffix = f" ({', '.join(bits)})" if bits else ""
            lines.append(f"- {item.company or 'A company'} is hiring a senior AI/ML role{suffix}.")
        for item in news[:2]:
            lines.append(f"- Market signal: {item.key_point}")
        if not lines:
            lines.append("- No new senior AI/ML openings or market signals today.")
        lines.append("- Watch: apply to the highest-scoring new role while the posting is fresh.")
        return "\n".join(lines)
