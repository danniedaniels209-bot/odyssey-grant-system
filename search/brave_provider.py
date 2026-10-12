import httpx

from search.base import SearchResult
from utils.retry import retry

BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"


@retry(times=3, delay=2, backoff=2, exceptions=(httpx.TransportError, httpx.TimeoutException, httpx.HTTPStatusError))
def _get(params: dict, headers: dict) -> httpx.Response:
    resp = httpx.get(BRAVE_URL, params=params, headers=headers, timeout=20)
    if resp.status_code >= 500:
        resp.raise_for_status()
    return resp


def search(query: str, api_key: str, max_results: int = 8) -> list[SearchResult]:
    resp = _get(
        {"q": query, "count": max_results},
        {"Accept": "application/json", "X-Subscription-Token": api_key},
    )
    resp.raise_for_status()
    data = resp.json()

    results = []
    for item in data.get("web", {}).get("results", []):
        results.append(
            SearchResult(
                url=item.get("url", ""),
                title=item.get("title", ""),
                snippet=item.get("description", "")[:500],
                content=item.get("description", ""),
                source="brave",
            )
        )
    return results
