import logging
import re

from llm.client import chat_json
from profile import OEF_PROFILE

log = logging.getLogger("llm.scoring")

YEAR_RE = re.compile(r"20\d{2}")


def _deadline_is_stale(deadline: str | None, today_iso: str) -> bool:
    """Deterministic backstop: if the deadline text names a year strictly
    before today's, it's from a past cycle no matter what the LLM concluded —
    this doesn't depend on the model reasoning about dates correctly."""
    if not deadline:
        return False
    years = [int(y) for y in YEAR_RE.findall(str(deadline))]
    if not years:
        return False
    return max(years) < int(today_iso[:4])

SYSTEM_PROMPT = """You score how well a grant OR award opportunity fits a specific
nonprofit's profile, with country eligibility as the first and most important check —
this organization should never be sent something it cannot actually apply for.

Step 1 — ELIGIBILITY CHECK (do this before scoring fit):
Look at the opportunity's stated geography/eligibility against the organization's
country (and broader region, given in its profile). Decide one of:
- "eligible": open to the organization's country, or open to its broader region, or
  open worldwide / not geographically restricted.
- "ineligible": explicitly restricted to a country/region/continent that excludes the
  organization (e.g. "US-based organizations only", "open to EU member states").
- "unclear": the page didn't state a geography/eligibility restriction either way.
An "ineligible" opportunity must always be a red_flag, regardless of how good a
thematic fit it looks like — do not score it highly just because the focus area matches.

Step 2 — FIT SCORE: given it passed (or was unclear on) eligibility, score thematic fit,
scale/budget fit, and how realistic applying actually is for an organization this size.

Respond with ONLY this JSON object:
{
  "fit_score": integer 0-100,
  "category": "Perfect Fit" | "Good Fit" | "Worth a Look" | "Poor Fit",
  "reason": "one or two sentences explaining the score, including the eligibility verdict",
  "eligibility": "eligible" | "ineligible" | "unclear",
  "red_flag": boolean,
  "red_flag_reason": string or null
}
Also flag red_flag (regardless of eligibility) when: the opportunity looks fake or
unverifiable, requires an advance fee to apply, is individual-only (not open to
organizations/NGOs), or its deadline has clearly already passed relative to today's
date."""


def score_grant(grant: dict, today_iso: str) -> dict:
    user_prompt = (
        f"Organization profile:\n{OEF_PROFILE}\n\n"
        f"Today's date: {today_iso}\n\n"
        f"Grant to score:\n{grant}"
    )

    data = chat_json(SYSTEM_PROMPT, user_prompt, temperature=0.1)
    if not isinstance(data, dict):
        data = {
            "fit_score": 0,
            "category": "Worth a Look",
            "reason": "Scoring failed; needs manual review.",
            "eligibility": "unclear",
            "red_flag": False,
            "red_flag_reason": None,
        }

    if _deadline_is_stale(grant.get("deadline"), today_iso):
        data["red_flag"] = True
        data["red_flag_reason"] = (
            f"Deadline ({grant.get('deadline')}) names a past year relative to today "
            f"({today_iso}) — this is an old/closed cycle."
        )

    return data
