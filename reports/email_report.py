import logging
import smtplib
from email.mime.text import MIMEText

import httpx

import config

log = logging.getLogger("reports.email")

CATEGORY_EMOJI = {
    "Perfect Fit": "🔴",
    "Good Fit": "🟠",
    "Worth a Look": "🟡",
    "Poor Fit": "⚪",
}


def build_html(grants: list, wa_link: str | None = None) -> str:
    eligible = [g for g in grants if not g["red_flag"]]
    ineligible = [g for g in grants if g["red_flag"]]
    perfect = [g for g in eligible if g["category"] == "Perfect Fit"]
    good = [g for g in eligible if g["category"] == "Good Fit"]
    worth_a_look = [g for g in eligible if g["category"] == "Worth a Look"]
    grants_count = len([g for g in eligible if g.get("opportunity_type") == "award"])

    rows = []
    for g in eligible:
        emoji = CATEGORY_EMOJI.get(g["category"], "⚪")
        type_badge = "🏆 Award" if g.get("opportunity_type") == "award" else "💰 Grant"
        rows.append(
            f"""
            <tr style="border-bottom:1px solid #E8DDD0;">
              <td style="padding:10px;">{emoji} <strong>{g['category'] or ''}</strong> ({g['fit_score']})</td>
              <td style="padding:10px;">{type_badge}</td>
              <td style="padding:10px;">{g['funder'] or ''}<br><span style="color:#777">{g['grant_name'] or ''}</span></td>
              <td style="padding:10px;">{g['amount'] or '—'} {g['currency'] or ''}</td>
              <td style="padding:10px;">{g['deadline'] or '—'}</td>
              <td style="padding:10px;">{g['enquiry_contact'] or '—'}</td>
              <td style="padding:10px;"><a href="{g['application_url']}" style="color:#F26522;">Apply</a></td>
            </tr>
            """
        )

    summary = (
        f"{len(eligible)} new opportunit{'y' if len(eligible) == 1 else 'ies'} found today — "
        f"{len(perfect)} perfect match{'es' if len(perfect) != 1 else ''}, "
        f"{len(good)} good fit{'s' if len(good) != 1 else ''}, "
        f"{len(worth_a_look)} worth a look."
    )
    eligibility_note = (
        f"<p style='color:#999;font-size:13px;'>{len(ineligible)} other result"
        f"{'s were' if len(ineligible) != 1 else ' was'} found but automatically filtered out "
        f"— not open to Nigeria/Africa, looked unverifiable, or had another red flag.</p>"
        if ineligible else ""
    )

    return f"""
    <html><body style="font-family:Nunito,Arial,sans-serif;background:#FDF8F3;padding:20px;">
      <h2 style="color:#1A1A2E;">Odyssey Grant Intelligence — Daily Report</h2>
      <p style="color:#1A1A2E;">{summary}</p>
      {eligibility_note}
      {f'<p><a href="{wa_link}" style="background:#25D366;color:#fff;padding:10px 16px;border-radius:6px;text-decoration:none;display:inline-block;">Forward to WhatsApp</a></p>' if wa_link else ''}
      <table style="width:100%;border-collapse:collapse;background:#fff;">
        <thead>
          <tr style="background:#FFF1E9;text-align:left;">
            <th style="padding:10px;">Fit</th>
            <th style="padding:10px;">Type</th>
            <th style="padding:10px;">Funder / Grant</th>
            <th style="padding:10px;">Amount</th>
            <th style="padding:10px;">Deadline</th>
            <th style="padding:10px;">Enquiries</th>
            <th style="padding:10px;">Link</th>
          </tr>
        </thead>
        <tbody>{''.join(rows) if rows else '<tr><td style="padding:10px;" colspan="7">No eligible new opportunities today.</td></tr>'}</tbody>
      </table>
    </body></html>
    """


def send_report(grants: list, wa_link: str | None = None) -> bool:
    """Returns True only on confirmed successful delivery — callers use this
    to decide whether it's safe to delete the grants from storage."""
    if not grants:
        log.info("No new grants — skipping email (nothing to report).")
        return True

    html = build_html(grants, wa_link)
    subject = f"Odyssey Grant Report — {len(grants)} new opportunities"

    if config.RESEND_API_KEY:
        return _send_via_resend(subject, html)
    elif config.GMAIL_ADDRESS and config.GMAIL_APP_PASSWORD:
        return _send_via_gmail(subject, html)
    else:
        log.error("No email sending method configured; report not sent.")
        return False


def send_alert(message: str):
    """Distinct from the normal digest — fires when the run itself broke
    (search provider down, NVIDIA key invalid, etc.) so a quiet day never
    gets confused with a broken system."""
    subject = "⚠️ Odyssey Grant System Alert"
    html = f"""
    <html><body style="font-family:Nunito,Arial,sans-serif;background:#FDF8F3;padding:20px;">
      <h2 style="color:#F26522;">Odyssey Grant Intelligence — System Alert</h2>
      <p style="color:#1A1A2E;white-space:pre-wrap;">{message}</p>
    </body></html>
    """
    if config.RESEND_API_KEY:
        _send_via_resend(subject, html)
    elif config.GMAIL_ADDRESS and config.GMAIL_APP_PASSWORD:
        _send_via_gmail(subject, html)
    else:
        log.error("No email sending method configured; alert not sent: %s", message)


def _send_via_resend(subject: str, html: str) -> bool:
    resp = httpx.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {config.RESEND_API_KEY}"},
        json={
            "from": config.RESEND_FROM_EMAIL or "grants@resend.dev",
            "to": [config.REPORT_EMAIL],
            "subject": subject,
            "html": html,
        },
        timeout=20,
    )
    if resp.status_code >= 400:
        log.error("Resend send failed: %s %s", resp.status_code, resp.text)
        return False
    log.info("Report sent via Resend to %s", config.REPORT_EMAIL)
    return True


def _send_via_gmail(subject: str, html: str) -> bool:
    msg = MIMEText(html, "html")
    msg["Subject"] = subject
    msg["From"] = config.GMAIL_ADDRESS
    msg["To"] = config.REPORT_EMAIL

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(config.GMAIL_ADDRESS, config.GMAIL_APP_PASSWORD)
            server.sendmail(config.GMAIL_ADDRESS, [config.REPORT_EMAIL], msg.as_string())
    except Exception as e:
        log.error("Gmail send failed: %s", e)
        return False
    log.info("Report sent via Gmail SMTP to %s", config.REPORT_EMAIL)
    return True
