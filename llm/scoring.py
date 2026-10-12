import logging

from llm.client import chat_json
from profile import OEF_PROFILE

log = logging.getLogger("llm.scoring")

SYSTEM_PROMPT = """You score how well a grant/funding opportunity fits a specific nonprofit's
profile. Respond with ONLY this JSON object:
{
  "fit_score": integer 0-100,
  "category": "Perfect Fit" | "Good Fit" | "Worth a Look" | "Poor Fit",
  "reason": "one or two sentences explaining the score",
  "red_flag": boolean,
  "red_flag_reason": string or null
}
A red flag is: the opportunity looks fake/unverifiable, requires an advance fee to apply,
excludes the organization's geography entirely, is individual-only (not open to NGOs), or
its deadline has clearly already passed relative to today's date."""


def score_grant(grant: dict, today_iso: str) -> dict:
    user_prompt = (
        f"Organization profile:\n{OEF_PROFILE}\n\n"
        f"Today's date: {today_iso}\n\n"
        f"Grant to score:\n{grant}"
    )

    data = chat_json(SYSTEM_PROMPT, user_prompt, temperature=0.1)
    if not isinstance(data, dict):
        return {
            "fit_score": 0,
            "category": "Worth a Look",
            "reason": "Scoring failed; needs manual review.",
            "red_flag": False,
            "red_flag_reason": None,
        }
    return data
