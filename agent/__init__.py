"""AI Job & Market Intelligence Agent.

An agentic pipeline that searches the web for senior AI/ML roles and market
news, screens each result with an LLM, remembers what it has seen, writes a
short daily digest, and tracks its own credit usage.

Built for the Nebius AI Builder Program credits:

* Tavily         -- web search for AI agents
* Nebius Token Factory -- LLM inference (via LangChain ``ChatNebius``)
* Nebius AI Cloud -- where the container is deployed (see deploy/)
* LangChain      -- prompt/structured-output orchestration
"""

__version__ = "0.1.0"

__all__ = [
    "config",
    "deliver",
    "llm",
    "memory",
    "models",
    "observability",
    "offline",
    "pipeline",
    "search",
    "summarize",
]
