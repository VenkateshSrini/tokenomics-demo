"""DuckDuckGo search tool. Output is deliberately not pre-trimmed beyond the snippet."""

from __future__ import annotations

from strands import tool

from .. import config


def _fake_results(query: str) -> str:
    """Canned, deliberately large result set for FAKE_LLM (no network)."""
    rows = [
        f"{i}. Example source {i} about {query}\n   https://example.com/source-{i}\n   "
        + ("Lorem ipsum product detail. " * 40)
        for i in range(1, 9)
    ]
    return "\n".join(rows)


@tool
def ddg_search(query: str, max_results: int = 6) -> str:
    """Search the web with DuckDuckGo and return title, URL and snippet for each result.

    Args:
        query: The search query.
        max_results: Maximum number of results to return.
    """
    cfg = config.get()
    if cfg.fake_llm:
        return _fake_results(query)
    try:
        from ddgs import DDGS

        results = DDGS().text(query, max_results=max_results or cfg.search_max_results)
    except Exception as exc:
        return f"Search unavailable ({type(exc).__name__}). Try again in a minute."
    if not results:
        return "No results found for this query."
    return "\n".join(
        f"{i}. {r.get('title', '')}\n   {r.get('href', '')}\n   {r.get('body', '')}" for i, r in enumerate(results, 1)
    )
