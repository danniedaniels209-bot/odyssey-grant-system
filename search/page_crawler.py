import io
import logging
import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader

from utils.retry import retry

log = logging.getLogger("search.page_crawler")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
}

# Anchor text/href hints worth following from a grant's landing page —
# this is how we reach the actual apply/eligibility/enquiry pages (and
# grant guideline PDFs) that search snippets alone usually don't surface.
LINK_KEYWORDS = [
    "apply", "application", "how to apply", "eligibility", "guidelines",
    "contact", "enquiry", "enquiries", "inquiry", "inquiries", "get in touch",
    "grant", "funding", "call for proposals", "rfp",
]

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")


@retry(times=2, delay=2, backoff=2, exceptions=(httpx.TransportError, httpx.TimeoutException))
def _get(url: str) -> httpx.Response:
    resp = httpx.get(url, headers=HEADERS, timeout=15, follow_redirects=True)
    resp.raise_for_status()
    return resp


def _fetch(url: str) -> bytes | None:
    try:
        return _get(url).content
    except Exception as e:
        log.warning("Fetch failed for %s: %s", url, e)
        return None


def _extract_html_text(html_bytes: bytes) -> str:
    soup = BeautifulSoup(html_bytes, "html.parser")
    for tag in soup(["script", "style", "nav", "footer"]):
        tag.decompose()
    return soup.get_text(separator=" ", strip=True)


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        return "\n".join((page.extract_text() or "") for page in reader.pages[:15])
    except Exception as e:
        log.warning("PDF parse failed: %s", e)
        return ""


def _is_pdf(url: str, content: bytes) -> bool:
    return url.lower().endswith(".pdf") or content[:5] == b"%PDF-"


def _page_text(url: str, content: bytes) -> str:
    return _extract_pdf_text(content) if _is_pdf(url, content) else _extract_html_text(content)


def _find_relevant_links(html_bytes: bytes, base_url: str, limit: int) -> list[str]:
    soup = BeautifulSoup(html_bytes, "html.parser")
    base_netloc = urlparse(base_url).netloc
    candidates = []
    seen = set()

    for a in soup.find_all("a", href=True):
        text = a.get_text(strip=True).lower()
        href = a["href"]
        is_pdf_link = href.lower().endswith(".pdf")
        matches = is_pdf_link or any(k in text for k in LINK_KEYWORDS) or any(k in href.lower() for k in LINK_KEYWORDS)
        if not matches:
            continue

        full_url = urljoin(base_url, href)
        if not full_url.startswith("http"):
            continue
        if urlparse(full_url).netloc != base_netloc:
            continue  # stay on the same site
        if full_url in seen or full_url == base_url:
            continue

        seen.add(full_url)
        candidates.append(full_url)
        if len(candidates) >= limit:
            break

    return candidates


def crawl(url: str, max_links: int = 6, max_depth: int = 2, max_pages: int = 10) -> dict:
    """
    Deep-crawl a search result for free using our own httpx+BeautifulSoup,
    rather than leaning on Tavily for breadth. Fetches the landing page,
    then follows on-site apply/eligibility/contact/enquiry links (and
    guideline PDFs) up to `max_depth` levels deep — e.g. landing page ->
    "How to Apply" page -> that page's own "Eligibility" link — bounded by
    `max_pages` total fetches so one result can't run away. Returns the
    combined text plus any enquiry emails found along the way.
    """
    out = {"full_text": "", "contacts": [], "crawled_urls": []}
    emails = set()
    text_chunks = []
    visited = set()
    frontier = [(url, 0)]  # (url, depth)

    while frontier and len(visited) < max_pages:
        current_url, depth = frontier.pop(0)
        if current_url in visited:
            continue
        visited.add(current_url)

        content = _fetch(current_url)
        if not content:
            continue

        out["crawled_urls"].append(current_url)
        text_chunks.append(_page_text(current_url, content))
        emails.update(EMAIL_RE.findall(content.decode("utf-8", errors="ignore")))

        if depth < max_depth and not _is_pdf(current_url, content):
            for link in _find_relevant_links(content, current_url, limit=max_links):
                if link not in visited and len(visited) + len(frontier) < max_pages:
                    frontier.append((link, depth + 1))

    out["full_text"] = "\n\n".join(text_chunks)[:16000]
    out["contacts"] = sorted(emails)
    return out
