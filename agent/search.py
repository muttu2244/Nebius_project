"""Thin search-tool clients.

Two implementations of the same tiny interface:

* :class:`TavilySearchClient` -- the real Tavily API (web search for AI agents).
* :class:`agent.offline.FakeSearchClient` -- deterministic, offline (tests/demo).
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from .models import SearchResult


@runtime_checkable
class SearchClient(Protocol):
    """Anything that can turn a query string into a list of search results."""

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        ...


#: How far back a news search may reach, in days.
NEWS_LOOKBACK_DAYS = 7


class SearchError(RuntimeError):
    """Raised when the search provider cannot answer."""


class TavilySearchClient:
    """Tavily-backed search client.

    The Tavily SDK is imported lazily so the offline/test path never needs the
    dependency installed or a network connection.
    """

    def __init__(self, api_key: str, *, timeout: float = 30.0) -> None:
        if not api_key:
            raise SearchError("TAVILY_API_KEY is not set")
        self.api_key = api_key
        self.timeout = timeout
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                from tavily import TavilyClient
            except ImportError as exc:  # pragma: no cover - depends on install
                raise SearchError(
                    "tavily-python is not installed; run: pip install tavily-python"
                ) from exc
            self._client = TavilyClient(api_key=self.api_key)
        return self._client

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        return self._run(query, max_results)

    def search_news(self, query: str, max_results: int) -> list[SearchResult]:
        """News-flavoured search for tech/business queries.

        Uses Tavily's ``news`` topic so results are recent coverage rather than
        evergreen pages, which is what the market-signals section needs.
        """

        return self._run(query, max_results, topic="news", days=NEWS_LOOKBACK_DAYS)

    def _run(
        self,
        query: str,
        max_results: int,
        *,
        topic: str | None = None,
        days: int | None = None,
    ) -> list[SearchResult]:
        client = self._get_client()
        kwargs: dict[str, Any] = {
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",
            "include_answer": False,
            "include_raw_content": False,
        }
        if topic:
            kwargs["topic"] = topic
        if days:
            kwargs["days"] = days
        try:
            payload = client.search(**kwargs)
        except Exception as exc:  # network, auth, quota -- all reported the same way
            raise SearchError(f"Tavily search failed for {query!r}: {exc}") from exc

        results: list[SearchResult] = []
        for raw in payload.get("results", []) or []:
            if not raw.get("url"):
                continue
            results.append(
                SearchResult(
                    title=(raw.get("title") or "").strip(),
                    url=raw["url"].strip(),
                    snippet=(raw.get("content") or "").strip(),
                    source_query=query,
                    score=float(raw.get("score") or 0.0),
                    published_date=raw.get("published_date"),
                )
            )
        return results
