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
    opportunity_type TEXT,
    grant_name TEXT,
    amount TEXT,
    currency TEXT,
    deadline TEXT,
    eligibility TEXT,
    eligibility_verdict TEXT,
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
ALTER TABLE grants ADD COLUMN IF NOT EXISTS opportunity_type TEXT;
ALTER TABLE grants ADD COLUMN IF NOT EXISTS eligibility_verdict TEXT;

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

-- Permanent, read-only record of every grant that has actually been
-- emailed out, kept only so the public dashboard has something to show.
-- A grant lands here at the same moment it's deleted from the `grants`
-- mailbox, so this table never blocks or duplicates the working pipeline.
CREATE TABLE IF NOT EXISTS report_history (
    id SERIAL PRIMARY KEY,
    url TEXT,
    funder TEXT,
    funder_type TEXT,
    opportunity_type TEXT,
    grant_name TEXT,
    amount TEXT,
    currency TEXT,
    deadline TEXT,
    eligibility TEXT,
    eligibility_verdict TEXT,
    geography TEXT,
    focus_areas TEXT,
    application_url TEXT,
    how_to_apply TEXT,
    enquiry_contact TEXT,
    fit_score INTEGER,
    category TEXT,
    fit_reason TEXT,
    red_flag BOOLEAN DEFAULT FALSE,
    sent_at TEXT NOT NULL
);
ALTER TABLE report_history ADD COLUMN IF NOT EXISTS opportunity_type TEXT;
ALTER TABLE report_history ADD COLUMN IF NOT EXISTS eligibility_verdict TEXT;

-- One row per run, for the dashboard's status section (last run time,
-- whether it's healthy) — independent of whether any grants were found.
CREATE TABLE IF NOT EXISTS run_log (
    id SERIAL PRIMARY KEY,
    run_date TEXT NOT NULL,
    weekday TEXT,
    sector_label TEXT,
    queries_run INTEGER,
    total_results INTEGER,
    new_grants_found INTEGER,
    email_sent BOOLEAN,
    status TEXT,
    created_at TEXT NOT NULL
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
            (url, funder, funder_type, opportunity_type, grant_name, amount, currency, deadline,
             eligibility, eligibility_verdict, geography, focus_areas, application_url, how_to_apply,
             enquiry_contact, fit_score, category, fit_reason, red_flag,
             red_flag_reason, source_query, first_seen)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (url) DO NOTHING""",
            (
                grant.get("application_url"),
                grant.get("funder"),
                grant.get("funder_type"),
                grant.get("opportunity_type"),
                grant.get("grant_name"),
                grant.get("amount"),
                grant.get("currency"),
                grant.get("deadline"),
                grant.get("eligibility"),
                score.get("eligibility"),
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


def archive_and_delete_grants(grants: list[dict], sent_at: str):
    """Call once a report containing these grants has actually been sent.
    Copies each non-red-flagged grant into the permanent (dashboard-facing)
    report_history table — red-flagged/ineligible ones are never archived
    or shown publicly, only dedup'd via seen_urls — then clears ALL of them
    (including red-flagged) from the grants mailbox in the same transaction,
    since every one here has already been processed either way."""
    if not grants:
        return
    with _connect() as conn:
        for g in grants:
            if g.get("red_flag"):
                continue
            conn.execute(
                """INSERT INTO report_history
                (url, funder, funder_type, opportunity_type, grant_name, amount, currency, deadline,
                 eligibility, eligibility_verdict, geography, focus_areas, application_url, how_to_apply,
                 enquiry_contact, fit_score, category, fit_reason, red_flag, sent_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    g.get("url"), g.get("funder"), g.get("funder_type"), g.get("opportunity_type"),
                    g.get("grant_name"), g.get("amount"), g.get("currency"), g.get("deadline"),
                    g.get("eligibility"), g.get("eligibility_verdict"), g.get("geography"),
                    g.get("focus_areas"), g.get("application_url"), g.get("how_to_apply"),
                    g.get("enquiry_contact"), g.get("fit_score"), g.get("category"),
                    g.get("fit_reason"), bool(g.get("red_flag")), sent_at,
                ),
            )
        conn.execute("DELETE FROM grants WHERE id = ANY(%s)", ([g["id"] for g in grants],))


def get_recent_history(limit: int = 200) -> list[dict]:
    with _connect() as conn:
        return conn.execute(
            "SELECT * FROM report_history ORDER BY sent_at DESC, fit_score DESC LIMIT %s", (limit,)
        ).fetchall()


def log_run(run_date: str, weekday: str, sector_label: str, queries_run: int, total_results: int,
            new_grants_found: int, email_sent: bool, status: str, created_at: str):
    with _connect() as conn:
        conn.execute(
            """INSERT INTO run_log
            (run_date, weekday, sector_label, queries_run, total_results, new_grants_found, email_sent, status, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (run_date, weekday, sector_label, queries_run, total_results, new_grants_found, email_sent, status, created_at),
        )


def get_recent_runs(limit: int = 30) -> list[dict]:
    with _connect() as conn:
        return conn.execute("SELECT * FROM run_log ORDER BY created_at DESC LIMIT %s", (limit,)).fetchall()
