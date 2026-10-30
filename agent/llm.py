"""LLM clients: Nebius Token Factory via LangChain, plus prompt template.

The pipeline only depends on the small :class:`LLMClient` protocol, so tests and
offline demos can swap in :class:`agent.offline.FakeLLM` without touching the
orchestration code.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from .config import Settings
from .models import FollowUpPlan, Judgement, SearchResult

CANDIDATE_PROFILE = """\
The candidate is a senior AI/ML engineer (Staff/Principal/Lead level) doing a
hands-on job search. Useful means: a senior AI/ML/MLOps/GenAI engineering or
architecture role, or news about AI hiring, AI salaries, or AI tooling that
changes how AI teams work. Not useful: junior/entry roles, sales or recruiting
spam, unrelated engineering, listicles, course ads, or generic hype.
"""

JUDGE_SYSTEM_PROMPT = """\
You are the screening stage of a personal AI job-and-market intelligence agent.
You read one search result and decide whether it is worth the candidate's time.

""" + CANDIDATE_PROFILE + """\

Be strict: when genuinely unsure, answer relevant=false and say why. Never invent
a company, salary, location, or seniority that is not in the text. Keep key_point
to one short line.
"""

FOLLOWUP_SYSTEM_PROMPT = """\
You drive the search loop of a job-and-market intelligence agent.
""" + CANDIDATE_PROFILE + """\

Given what has already been found and which queries were already run, decide
whether one more round of searching would add real value. Reply done=true when
the coverage already looks sufficient, or supply at most 2 short, specific new
queries that fill a genuine gap (for example a missing role level or a missing
market topic). Do not repeat or lightly reword an existing query.
"""

SUMMARIZE_SYSTEM_PROMPT = """\
You are writing a short daily briefing for a senior AI/ML engineer.
""" + CANDIDATE_PROFILE + """\

Write 5-8 tight bullet points. Each bullet must carry a concrete fact from the
supplied items (company, role, seniority, location, salary, or a market signal)
and must not repeat the same fact twice. Then add a final line starting with
"Watch:" naming the single most actionable thing the candidate should do next.
Use plain text bullets starting with "- ". Do not invent anything that is not in
the supplied items. If there is nothing useful, say exactly: "Nothing worth your
time today."
"""


class LLMError(RuntimeError):
    """Raised when the model cannot be reached or keeps returning garbage."""


@dataclass
class TokenUsage:
    """Running token counters, filled by the live client only."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0
    failures: int = 0
    per_call: list[dict[str, Any]] = field(default_factory=list)

    def add(self, prompt: int, completion: int, label: str) -> None:
        self.prompt_tokens += max(prompt, 0)
        self.completion_tokens += max(completion, 0)
        self.calls += 1
        self.per_call.append(
            {"label": label, "prompt_tokens": prompt, "completion_tokens": completion}
        )


@runtime_checkable
class LLMClient(Protocol):
    def judge(self, result: SearchResult) -> Judgement:
        ...

    def plan_followups(
        self, findings: list[Judgement], already_asked: list[str], max_queries: int
    ) -> FollowUpPlan:
        ...

    def summarize(self, items: list[Judgement], run_date: str) -> str:
        ...


def retry_call(fn, *, attempts: int, backoff: float, label: str):
    """Call ``fn`` with a small bounded retry -- a flaky model must not lose a run."""

    last_error: Exception | None = None
    for attempt in range(max(attempts, 1)):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - deliberately broad: any provider error
            last_error = exc
            if attempt + 1 < max(attempts, 1):
                time.sleep(backoff * (attempt + 1))
    raise LLMError(f"{label} failed after {attempts} attempt(s): {last_error}") from last_error


def _usage_from_response(response: Any) -> tuple[int, int]:
    """Best-effort token extraction from a LangChain message."""

    metadata = getattr(response, "response_metadata", None) or {}
    usage = metadata.get("token_usage") or metadata.get("usage") or {}
    prompt = usage.get("prompt_tokens") or usage.get("input_tokens") or 0
    completion = usage.get("completion_tokens") or usage.get("output_tokens") or 0
    if not prompt and not completion:
        # Estimate from characters so the budget gauge keeps working.
        text = getattr(response, "content", "")
        prompt = max(len(str(text)) // 4, 1)
        completion = max(len(str(text)) // 4, 1)
    return int(prompt), int(completion)


class NebiusLLM:
    """LangChain ``ChatNebius`` client speaking to Nebius Token Factory."""

    def __init__(self, settings: Settings) -> None:
        if not settings.nebius_api_key:
            raise LLMError("NEBIUS_API_KEY is not set")
        self.settings = settings
        self.usage = TokenUsage()
        self._chains: dict[str, Any] = {}

    # -- chain construction (lazy, so importing this module stays cheap) -----
    def _chat(self) -> Any:
        if "chat" not in self._chains:
            try:
                from langchain_nebius import ChatNebius
            except ImportError as exc:  # pragma: no cover - depends on install
                raise LLMError(
                    "langchain-nebius is not installed; run: pip install langchain-nebius"
                ) from exc
            self._chains["chat"] = ChatNebius(
                model=self.settings.nebius_model,
                api_key=self.settings.nebius_api_key,
                base_url=self.settings.nebius_base_url,
                temperature=0,
                timeout=self.settings.http_timeout_seconds,
            )
        return self._chains["chat"]

    def _structured_chain(self, key: str, system_prompt: str, schema: type[Any]) -> Any:
        if key not in self._chains:
            from langchain_core.prompts import ChatPromptTemplate

            prompt = ChatPromptTemplate.from_messages(
                [("system", system_prompt), ("human", "{payload}")]
            )
            self._chains[key] = prompt | self._chat().with_structured_output(schema)
        return self._chains[key]

    def _invoke_structured(self, key: str, system_prompt: str, schema: type[Any], payload: str):
        chain = self._structured_chain(key, system_prompt, schema)

        def call() -> Any:
            response = chain.invoke({"payload": payload})
            prompt_tokens, completion_tokens = _usage_from_response(response)
            self.usage.add(prompt_tokens, completion_tokens, key)
            return response

        return retry_call(
            call,
            attempts=self.settings.llm_max_retries + 1,
            backoff=self.settings.llm_retry_backoff_seconds,
            label=key,
        )

    # -- the three jobs the agent asks the model to do ----------------------
    def judge(self, result: SearchResult) -> Judgement:
        payload = (
            f"Today is {self.settings.run_date}.\n"
            f"Search result to screen:\n{result.as_prompt_text()}"
        )
        raw = self._invoke_structured("judge", JUDGE_SYSTEM_PROMPT, Judgement, payload)
        return raw if isinstance(raw, Judgement) else Judgement.model_validate(raw)

    def plan_followups(
        self, findings: list[Judgement], already_asked: list[str], max_queries: int
    ) -> FollowUpPlan:
        summary_lines = [
            f"- [{item.category}/{item.quality_score}] {item.key_point or item.reason}"
            for item in findings[:25]
        ]
        payload = (
            f"Queries already run:\n" + "\n".join(f"- {q}" for q in already_asked) + "\n\n"
            f"Findings so far:\n" + ("\n".join(summary_lines) or "- (none yet)") + "\n\n"
            f"Return at most {max_queries} new queries."
        )
        raw = self._invoke_structured("followup", FOLLOWUP_SYSTEM_PROMPT, FollowUpPlan, payload)
        plan = raw if isinstance(raw, FollowUpPlan) else FollowUpPlan.model_validate(raw)
        plan.queries = [q.strip() for q in plan.queries if q and q.strip()][:max_queries]
        if not plan.queries:
            plan.done = True
        return plan

    def summarize(self, items: list[Judgement], run_date: str) -> str:
        body = "\n\n".join(
            f"Title: {item.key_point or item.reason}\n"
            f"Company: {item.company or 'unknown'} | Seniority: {item.seniority or 'unknown'} | "
            f"Location: {item.location or 'unknown'} | Salary: {item.salary or 'not stated'}\n"
            f"Category: {item.category} | Score: {item.quality_score}"
            for item in items
        )
        payload = f"Date: {run_date}\nItems ({len(items)}):\n{body}"

        def call() -> str:
            chat = self._chat()
            from langchain_core.messages import HumanMessage, SystemMessage

            response = chat.invoke(
                [
                    SystemMessage(content=SUMMARIZE_SYSTEM_PROMPT),
                    HumanMessage(content=payload),
                ]
            )
            prompt_tokens, completion_tokens = _usage_from_response(response)
            self.usage.add(prompt_tokens, completion_tokens, "summarize")
            content = response.content
            if isinstance(content, list):  # some providers return content blocks
                content = " ".join(
                    block.get("text", "") if isinstance(block, dict) else str(block)
                    for block in content
                )
            return str(content).strip()

        return retry_call(
            call,
            attempts=self.settings.llm_max_retries + 1,
            backoff=self.settings.llm_retry_backoff_seconds,
            label="summarize",
        )
