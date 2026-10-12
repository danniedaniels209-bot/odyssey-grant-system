import os
import sqlite3
from contextlib import contextmanager

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS grants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
    red_flag INTEGER DEFAULT 0,
    red_flag_reason TEXT,
    source_query TEXT,
    first_seen TEXT NOT NULL,
    reported INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS seen_urls (
    url TEXT PRIMARY KEY,
    first_seen TEXT NOT NULL
);

-- Search results waiting to be crawled/extracted/scored. A result stays
-- here (and is NOT in seen_urls yet) until it's actually been processed,
-- so a mid-run NVIDIA rate limit leaves it intact for the next run to pick
-- back up instead of losing it.
CREATE TABLE IF NOT EXISTS pending_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
    os.makedirs(os.path.dirname(config.DATABASE_PATH) or ".", exist_ok=True)
    with _connect() as conn:
        conn.executescript(SCHEMA)


@contextmanager
def _connect():
    conn = sqlite3.connect(config.DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def is_seen(url: str) -> bool:
    with _connect() as conn:
        row = conn.execute("SELECT 1 FROM seen_urls WHERE url = ?", (url,)).fetchone()
        return row is not None


def mark_seen(url: str, today_iso: str):
    with _connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO seen_urls (url, first_seen) VALUES (?, ?)",
            (url, today_iso),
        )


def save_grant(grant: dict, score: dict, source_query: str, today_iso: str):
    with _connect() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO grants
            (url, funder, funder_type, grant_name, amount, currency, deadline,
             eligibility, geography, focus_areas, application_url, how_to_apply,
             enquiry_contact, fit_score, category, fit_reason, red_flag,
             red_flag_reason, source_query, first_seen)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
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
                1 if score.get("red_flag") else 0,
                score.get("red_flag_reason"),
                source_query,
                today_iso,
            ),
        )


def enqueue_pending(url: str, title: str, snippet: str, content: str, source: str, source_query: str, today_iso: str):
    with _connect() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO pending_results
            (url, title, snippet, content, source, source_query, queued_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (url, title, snippet, content, source, source_query, today_iso),
        )


def get_pending() -> list[sqlite3.Row]:
    with _connect() as conn:
        return conn.execute("SELECT * FROM pending_results ORDER BY id ASC").fetchall()


def count_pending() -> int:
    with _connect() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM pending_results").fetchone()
        return row["c"]


def delete_pending(pending_id: int):
    with _connect() as conn:
        conn.execute("DELETE FROM pending_results WHERE id = ?", (pending_id,))


def bump_pending_attempts(pending_id: int):
    with _connect() as conn:
        conn.execute("UPDATE pending_results SET attempts = attempts + 1 WHERE id = ?", (pending_id,))


def get_unreported_grants() -> list[sqlite3.Row]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM grants WHERE reported = 0 ORDER BY fit_score DESC"
        ).fetchall()
        return rows


def mark_reported(ids: list[int]):
    if not ids:
        return
    with _connect() as conn:
        conn.executemany("UPDATE grants SET reported = 1 WHERE id = ?", [(i,) for i in ids])
