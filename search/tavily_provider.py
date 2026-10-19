import logging

import httpx

from search.base import SearchResult
from utils.retry import retry

log = logging.getLogger("search.tavily")

TAVILY_URL = "https://api.tavily.com/search"

# Tavily returns 432/433 for plan/quota limits and 429 for rate limiting.
QUOTA_STATUS_CODES = {429, 432, 433}


def search_rotating(query: str, keys: list[str], max_results: int = 4) -> list[SearchResult]:
    """Try each key in order; on a quota/rate-limit response, move to the
    next key instead of failing the whole run."""
    last_error = None
    for key in keys:
        try:
            return search(query, key, max_results)
        except httpx.HTTPStatusError as e:
            if e.response.status_code in QUOTA_STATUS_CODES:
                log.warning(
                    "Tavily key ending in ...%s hit quota/rate limit (HTTP %s), rotating to next key",
                    key[-4:], e.response.status_code,
                )
                last_error = e
                continue
            raise
    if last_error:
        raise last_error
    return []


@retry(times=3, delay=2, backoff=2, exceptions=(httpx.TransportError, httpx.TimeoutException, httpx.HTTPStatusError))
def _post(payload: dict) -> httpx.Response:
    resp = httpx.post(TAVILY_URL, json=payload, timeout=20)
    if resp.status_code >= 500:
        resp.raise_for_status()  # let transient 5xx trigger a retry
    return resp


def search(query: str, api_key: str, max_results: int = 4) -> list[SearchResult]:
    resp = _post(
        {
            "api_key": api_key,
            "query": query,
            "search_depth": "basic",
            "include_raw_content": False,
            "max_results": max_results,
        }
    )
    resp.raise_for_status()
    data = resp.json()

    results = []
    for item in data.get("results", []):
        results.append(
            SearchResult(
                url=item.get("url", ""),
                title=item.get("title", ""),
                snippet=item.get("content", "")[:500],
                content=item.get("content", ""),
                source="tavily",
            )
        )
    return results
