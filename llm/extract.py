import logging

from llm.client import chat_json
from search.base import SearchResult

log = logging.getLogger("llm.extract")

SYSTEM_PROMPT = """You extract structured grant/funding-opportunity data from a web page's
title and content (the content may include text crawled from the page's own apply/
eligibility/contact/enquiry sub-pages, not just the landing page). If the page does NOT
describe an actual grant, sponsorship, CSR fund, or competition that organizations/NGOs
can apply to (e.g. it's a news article, a homepage with no specific program, or unrelated
content), respond with exactly: {"is_grant": false}

If it IS a real funding opportunity, respond with ONLY this JSON object (use null for
anything not stated on the page, do not guess):
{
  "is_grant": true,
  "funder": string,
  "funder_type": "bank" | "corporate" | "foundation" | "embassy" | "government" | "multilateral" | "competition" | "other",
  "grant_name": string,
  "amount": string or null,
  "currency": string or null,
  "deadline": string or null,
  "eligibility": string or null,
  "geography": string or null,
  "focus_areas": string or null,
  "application_url": string,
  "how_to_apply": string or null,
  "enquiry_contact": string or null
}
For enquiry_contact, pick the single best email/phone for questions about this specific
grant if one appears in the content or in the candidate contacts list given to you —
prefer a grants/programs-specific address over a generic info@ address if both exist."""


def extract_grant(result: SearchResult, crawled: dict | None = None) -> dict | None:
    crawled = crawled or {}
    content = crawled.get("full_text") or result.content or result.snippet
    contacts = crawled.get("contacts") or []

    user_prompt = (
        f"URL: {result.url}\n"
        f"Title: {result.title}\n"
        f"Candidate contact emails found on this page/its linked pages: {contacts}\n"
        f"Content:\n{content[:6000]}"
    )

    data = chat_json(SYSTEM_PROMPT, user_prompt, temperature=0.1)
    if not isinstance(data, dict):
        return None
    if not data.get("is_grant"):
        return None

    data.setdefault("application_url", result.url)
    if not data.get("application_url"):
        data["application_url"] = result.url
    return data
