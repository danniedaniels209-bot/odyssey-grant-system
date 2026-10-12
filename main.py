import logging
from datetime import datetime, timezone

import config
from llm.client import NvidiaRateLimited
from llm.queries import generate_queries
from llm.extract import extract_grant
from llm.scoring import score_grant
from profile import SECTOR_ROTATION
from search.aggregator import search_query
from search import page_crawler
from search.base import SearchResult
from storage import db
from reports import email_report, whatsapp_report

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")


def process_pending_queue(today_iso: str) -> bool:
    """
    Crawl/extract/score everything currently queued, oldest first. Returns
    True if the queue was fully drained, False if it had to stop early due
    to a persistent NVIDIA rate limit — in which case whatever's left stays
    in the queue (untouched) for the next run to pick back up.
    """
    pending_rows = db.get_pending()
    if not pending_rows:
        return True

    log.info("Processing %d queued result(s)...", len(pending_rows))
    for row in pending_rows:
        result = SearchResult(
            url=row["url"], title=row["title"] or "", snippet=row["snippet"] or "",
            content=row["content"] or "", source=row["source"] or "",
        )
        try:
            crawled = page_crawler.crawl(result.url)
            if crawled["crawled_urls"]:
                log.info("  crawled %d page(s) from %s", len(crawled["crawled_urls"]), result.url)

            grant = extract_grant(result, crawled)
            if grant:
                score = score_grant(grant, today_iso)
                db.save_grant(grant, score, row["source_query"], today_iso)
                log.info(
                    "  NEW GRANT: %s — %s (fit %s, %s)",
                    grant.get("funder"), grant.get("grant_name"),
                    score.get("fit_score"), score.get("category"),
                )

            db.mark_seen(result.url, today_iso)
            db.delete_pending(row["id"])

        except NvidiaRateLimited:
            remaining = db.count_pending()
            log.warning(
                "NVIDIA NIM still rate-limited — pausing with %d item(s) left in the queue. "
                "They will be processed automatically on the next run once the limit resets.",
                remaining,
            )
            email_report.send_alert(
                f"NVIDIA NIM hit a persistent rate limit / quota exhaustion during today's "
                f"({today_iso}) run. {remaining} search result(s) are saved in the queue and "
                f"will be processed automatically on the next run once the limit resets — "
                f"nothing was lost."
            )
            return False

    return True


def run():
    optional_off = config.validate()
    for note in optional_off:
        log.warning("Running without: %s", note)

    today = datetime.now(timezone.utc)
    today_iso = today.strftime("%Y-%m-%d")
    weekday = today.strftime("%A")

    db.init_db()

    sector_label = "(resuming previous run's backlog only)"
    queries_count = 0
    total_results = 0
    run_status = "ok"

    already_pending = db.count_pending()
    if already_pending:
        log.info("Resuming %d item(s) left over from a previous run before starting today's sweep.", already_pending)
    drained = process_pending_queue(today_iso)
    if not drained:
        run_status = "rate_limited"

    if drained:
        sector = SECTOR_ROTATION[weekday]
        sector_label = sector["label"]
        log.info("Today (%s, %s): sector focus = %s", weekday, today_iso, sector["label"])

        try:
            queries = generate_queries(sector["label"], sector["funders"], config.MAX_QUERIES_PER_RUN)
        except NvidiaRateLimited:
            log.warning("NVIDIA NIM rate-limited during query generation — skipping today's new sweep, reporting what's already found.")
            email_report.send_alert(
                f"NVIDIA NIM was rate-limited while generating today's ({today_iso}) search "
                f"queries, so no new sweep ran. Will retry automatically on the next run."
            )
            queries = []
            run_status = "rate_limited"

        queries_count = len(queries)
        log.info("Generated %d queries", queries_count)

        queries_with_zero_results = 0

        for i, query in enumerate(queries, 1):
            log.info("[%d/%d] searching: %s", i, len(queries), query)
            results = search_query(query)
            log.info("  -> %d results", len(results))
            total_results += len(results)
            if not results:
                queries_with_zero_results += 1

            for result in results:
                if db.is_seen(result.url):
                    continue
                db.enqueue_pending(result.url, result.title, result.snippet, result.content, result.source, query, today_iso)

        if queries and total_results == 0:
            run_status = "zero_results"
            email_report.send_alert(
                f"The grant search run on {today_iso} ({weekday}, sector: {sector['label']}) "
                f"returned ZERO search results across all {len(queries)} queries. This almost "
                f"always means a search provider is down or an API key/quota problem — it does "
                f"NOT mean there are no grants this week. Check Tavily/Brave keys and quotas."
            )
        elif queries_with_zero_results:
            log.warning(
                "%d/%d queries returned zero results this run (not alerting — partial results still came through).",
                queries_with_zero_results, len(queries),
            )

        process_pending_queue(today_iso)

    grants_for_report = [dict(row) for row in db.get_all_grants()]

    wa_link = whatsapp_report.build_wa_link(grants_for_report)
    email_sent = email_report.send_report(grants_for_report, wa_link)
    whatsapp_report.send_report(grants_for_report)

    if grants_for_report:
        if email_sent:
            db.archive_and_delete_grants(grants_for_report, today_iso)
            log.info(
                "Archived %d grant(s) to report_history (for the dashboard) and cleared them from the mailbox.",
                len(grants_for_report),
            )
        else:
            run_status = "email_failed"
            log.warning(
                "Email send failed — keeping %d grant(s) in storage so they're retried on the next run.",
                len(grants_for_report),
            )

    db.log_run(
        run_date=today_iso, weekday=weekday, sector_label=sector_label,
        queries_run=queries_count, total_results=total_results,
        new_grants_found=len(grants_for_report), email_sent=email_sent,
        status=run_status, created_at=today.isoformat(),
    )
    log.info("Report dispatch complete.")


if __name__ == "__main__":
    try:
        run()
    except Exception as e:
        log.exception("Run crashed")
        today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        try:
            email_report.send_alert(f"The grant search run crashed with an error:\n\n{e}")
        except Exception:
            log.exception("Also failed to send the crash alert email")
        try:
            db.log_run(
                run_date=today_iso, weekday=datetime.now(timezone.utc).strftime("%A"),
                sector_label="(crashed)", queries_run=0, total_results=0,
                new_grants_found=0, email_sent=False, status="crashed",
                created_at=datetime.now(timezone.utc).isoformat(),
            )
        except Exception:
            log.exception("Also failed to log the crash to run_log")
        raise
