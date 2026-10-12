import httpx
from bs4 import BeautifulSoup

from search.base import SearchResult
from utils.retry import retry

DDG_LITE_URL = "https://lite.duckduckgo.com/lite/"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
}


@retry(times=2, delay=2, backoff=2, exceptions=(httpx.TransportError, httpx.TimeoutException))
def _post(data: dict) -> httpx.Response:
    return httpx.post(DDG_LITE_URL, data=data, headers=HEADERS, timeout=20)


def search(query: str, max_results: int = 5) -> list[SearchResult]:
    """Last-resort fallback only. Not an official API; keep call volume low."""
    resp = _post({"q": query})
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    results = []
    for link in soup.select("a.result-link")[:max_results]:
        url = link.get("href", "")
        title = link.get_text(strip=True)
        snippet_tag = link.find_parent("tr")
        snippet = ""
        if snippet_tag:
            next_row = snippet_tag.find_next_sibling("tr")
            if next_row:
                snippet = next_row.get_text(strip=True)
        if url:
            results.append(
                SearchResult(url=url, title=title, snippet=snippet[:500], content=snippet, source="duckduckgo")
            )
    return results
