"""One-off manual smoke test: NVIDIA NIM + Tavily, no email/WhatsApp needed."""
import logging
from datetime import datetime, timezone

from llm.queries import generate_queries
from llm.extract import extract_grant
from llm.scoring import score_grant
from profile import SECTOR_ROTATION
from search.aggregator import search_query

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

today = datetime.now(timezone.utc)
weekday = today.strftime("%A")
sector = SECTOR_ROTATION[weekday]
print(f"\n=== Sector for {weekday}: {sector['label']} ===")

print("\n--- Generating 5 test queries via NVIDIA NIM ---")
queries = generate_queries(sector["label"], sector["funders"], max_queries=5)
for q in queries:
    print(" •", q)

if not queries:
    print("No queries generated — stopping.")
    raise SystemExit(1)

test_query = queries[0]
print(f"\n--- Searching Tavily for: {test_query!r} ---")
results = search_query(test_query)
print(f"Got {len(results)} results")
for r in results:
    print(f" [{r.source}] {r.title} -> {r.url}")

if not results:
    print("No search results — stopping.")
    raise SystemExit(1)

print("\n--- Extracting grant data from first result via NVIDIA NIM ---")
first = results[0]
grant = extract_grant(first)
print("Extracted:", grant)

if grant:
    print("\n--- Scoring grant via NVIDIA NIM ---")
    score = score_grant(grant, today.strftime("%Y-%m-%d"))
    print("Score:", score)
else:
    print("(Model judged this result not to be a real grant page — expected sometimes.)")

print("\n=== Smoke test complete ===")
