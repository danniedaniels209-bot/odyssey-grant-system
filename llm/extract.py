import logging

from llm.client import chat_json
from search.base import SearchResult

log = logging.getLogger("llm.extract")

SYSTEM_PROMPT = """You extract structured opportunity data from a web page's title and
content (the content may include text crawled from the page's own apply/eligibility/
contact/enquiry sub-pages, not just the landing page).

Two kinds of opportunity both count here, equally:
- GRANT: a fund, sponsorship, CSR program, or call for proposals that gives money or
  in-kind support to organizations/NGOs.
- AWARD: a prize, fellowship, recognition, or competition that organizations/NGOs or
  their staff/beneficiaries can apply for or be nominated for — even if the primary
  value is non-cash (equipment, mentorship, a trip, media visibility, a title).

If the page does NOT describe an actual instance of either (e.g. it's a news article
about someone else winning something, a homepage with no specific program, or unrelated
content), respond with exactly: {"is_grant": false}

If it IS a real grant or award, respond with ONLY this JSON object (use null for
anything not stated on the page, do not guess):
{
  "is_grant": true,
  "opportunity_type": "grant" | "award",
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
For geography and eligibility, be as specific as the page actually states (country/
region named, organization type required, etc.) — this is used afterwards to check
whether a Nigeria-based NGO can actually apply, so do not paraphrase away a country
restriction or soften it.
For enquiry_contact, pick the single best email/phone for questions about this specific
opportunity if one appears in the content or in the candidate contacts list given to
you — prefer a grants/programs-specific address over a generic info@ address if both
exist.

IMPORTANT — ground every field ONLY in the Content text given below. Do not fill in a
deadline, amount, or cycle detail from what you remember about this funder's typical/past
programs — funders change these every year, and your training data may be out of date.
If the Content doesn't explicitly state a detail, use null for it. If the Content itself
describes a program that has already closed or concluded (past winners announced,
"applications closed", a deadline year clearly before today), still extract it faithfully
(don't invent a future date) — the scoring step will filter it out as stale."""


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
