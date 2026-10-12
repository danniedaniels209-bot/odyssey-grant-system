import logging
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

import config

log = logging.getLogger("storage.db")

SCHEMA = """
-- Grants currently waiting to be emailed. A row is deleted as soon as its
-- report has been sent successfully — this table is a mailbox, not an
-- archive. Long-term dedup lives in seen_urls instead.
CREATE TABLE IF NOT EXISTS grants (
    id SERIAL PRIMARY KEY,
    url TEXT UNIQUE NOT NULL,
    funder TEXT,
    funder_type TEXT,
    grant_name TEXT,
    amount TEXT,
    currency TEXT,
    deadline TEXT,
    eligibility TEXT,
    geography TEXT,
    focus_areas TEXT,
    application_url TEXT,
    how_to_apply TEXT,
    enquiry_contact TEXT,
    fit_score INTEGER,
    category TEXT,
    fit_reason TEXT,
    red_flag BOOLEAN DEFAULT FALSE,
    red_flag_reason TEXT,
    source_query TEXT,
    first_seen TEXT NOT NULL
);

-- Permanent memory of every grant URL ever processed, so the same grant is
-- never re-surfaced in a later sweep even after its grants row is deleted.
CREATE TABLE IF NOT EXISTS seen_urls (
    url TEXT PRIMARY KEY,
    first_seen TEXT NOT NULL
);

-- Search results waiting to be crawled/extracted/scored. A result stays
-- here (and is NOT in seen_urls yet) until it's actually been processed,
-- so a mid-run NVIDIA rate limit leaves it intact for the next run to pick
-- back up instead of losing it.
CREATE TABLE IF NOT EXISTS pending_results (
    id SERIAL PRIMARY KEY,
    url TEXT UNIQUE NOT NULL,
    title TEXT,
    snippet TEXT,
    content TEXT,
    source TEXT,
    source_query TEXT,
    queued_at TEXT NOT NULL,
    attempts INTEGER DEFAULT 0
);
"""


def init_db():
    with _connect() as conn:
        conn.execute(SCHEMA)


@contextmanager
def _connect():
    conn = psycopg.connect(config.DATABASE_URL, row_factory=dict_row)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def is_seen(url: str) -> bool:
    with _connect() as conn:
        row = conn.execute("SELECT 1 FROM seen_urls WHERE url = %s", (url,)).fetchone()
        return row is not None


def mark_seen(url: str, today_iso: str):
    with _connect() as conn:
        conn.execute(
            "INSERT INTO seen_urls (url, first_seen) VALUES (%s, %s) ON CONFLICT (url) DO NOTHING",
            (url, today_iso),
        )


def save_grant(grant: dict, score: dict, source_query: str, today_iso: str):
    with _connect() as conn:
        conn.execute(
            """INSERT INTO grants
            (url, funder, funder_type, grant_name, amount, currency, deadline,
             eligibility, geography, focus_areas, application_url, how_to_apply,
             enquiry_contact, fit_score, category, fit_reason, red_flag,
             red_flag_reason, source_query, first_seen)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (url) DO NOTHING""",
            (
                grant.get("application_url"),
                grant.get("funder"),
                grant.get("funder_type"),
                grant.get("grant_name"),
                grant.get("amount"),
                grant.get("currency"),
                grant.get("deadline"),
                grant.get("eligibility"),
                grant.get("geography"),
                grant.get("focus_areas"),
                grant.get("application_url"),
                grant.get("how_to_apply"),
                grant.get("enquiry_contact"),
                score.get("fit_score"),
                score.get("category"),
                score.get("reason"),
                bool(score.get("red_flag")),
                score.get("red_flag_reason"),
                source_query,
                today_iso,
            ),
        )


def enqueue_pending(url: str, title: str, snippet: str, content: str, source: str, source_query: str, today_iso: str):
    with _connect() as conn:
        conn.execute(
            """INSERT INTO pending_results
            (url, title, snippet, content, source, source_query, queued_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (url) DO NOTHING""",
            (url, title, snippet, content, source, source_query, today_iso),
        )


def get_pending() -> list[dict]:
    with _connect() as conn:
        return conn.execute("SELECT * FROM pending_results ORDER BY id ASC").fetchall()


def count_pending() -> int:
    with _connect() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM pending_results").fetchone()
        return row["c"]


def delete_pending(pending_id: int):
    with _connect() as conn:
        conn.execute("DELETE FROM pending_results WHERE id = %s", (pending_id,))


def bump_pending_attempts(pending_id: int):
    with _connect() as conn:
        conn.execute("UPDATE pending_results SET attempts = attempts + 1 WHERE id = %s", (pending_id,))


def get_all_grants() -> list[dict]:
    """Every grant currently in storage is, by definition, not yet reported
    — a grant is deleted the moment its email report sends successfully."""
    with _connect() as conn:
        return conn.execute("SELECT * FROM grants ORDER BY fit_score DESC").fetchall()


def delete_grants(ids: list[int]):
    """Call once a report containing these grants has actually been sent —
    storage only needs to hold a grant until it's been emailed out."""
    if not ids:
        return
    with _connect() as conn:
        conn.execute("DELETE FROM grants WHERE id = ANY(%s)", (ids,))
