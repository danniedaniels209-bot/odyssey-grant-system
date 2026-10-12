import logging

from llm.client import chat_json
from profile import OEF_PROFILE, OPEN_NET_QUERIES

log = logging.getLogger("llm.queries")

SYSTEM_PROMPT = """You generate web search queries to find real, currently-open grant,
sponsorship, and CSR funding opportunities for a Nigerian STEM-education nonprofit.

You will be given a seed list of known funders for today's sector focus. This list is
NOT exhaustive and must NOT be treated as a hardcoded limit — it exists only so you
never start from nothing. Use your own knowledge of the sector to also think of other
real organizations, programs, or funding bodies in the same space that are not named in
the seed list, and write queries for those too. The goal is the broadest real coverage
of the sector, not just ticking off the given names.

Given the organization's profile, write varied, specific search queries likely to
surface real grant pages (not generic homepages). Mix in the current or next year,
words like "apply", "grant", "application open", "call for proposals", "sponsorship",
"CSR" where natural. Avoid duplicates.
Respond with ONLY a JSON array of strings, nothing else."""


def generate_queries(sector_label: str, funders: list[str], max_queries: int) -> list[str]:
    budget_for_funders = max(max_queries - len(OPEN_NET_QUERIES), 5)

    user_prompt = (
        f"Organization profile:\n{OEF_PROFILE}\n\n"
        f"Today's sector focus: {sector_label}\n"
        f"Seed list of known funders in this sector (non-exhaustive — add others you "
        f"know of in the same sector too): {funders}\n\n"
        f"Generate up to {budget_for_funders} search queries. Cover as many seed funders "
        f"as the budget allows (combine related ones into one query if tight), AND "
        f"include queries for other real funders in this sector that you know of but "
        f"are not in the seed list."
    )

    queries = chat_json(SYSTEM_PROMPT, user_prompt)
    if not isinstance(queries, list):
        log.warning("Query generation did not return a list, falling back to funder names")
        queries = [f"{f} grant application 2026" for f in funders[:budget_for_funders]]

    queries = [q for q in queries if isinstance(q, str) and q.strip()]
    queries = queries[:budget_for_funders]

    all_queries = queries + OPEN_NET_QUERIES
    return all_queries[:max_queries]
