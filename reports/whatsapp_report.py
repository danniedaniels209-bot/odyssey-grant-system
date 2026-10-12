import logging
import urllib.parse

import httpx

import config

log = logging.getLogger("reports.whatsapp")


def _build_message(grants: list) -> str | None:
    top = [g for g in grants if not g["red_flag"]][:3]
    if not top:
        return None

    lines = [f"🔔 {len(grants)} new grant(s) found today!", ""]
    for g in top:
        lines.append(
            f"• {g['funder'] or 'Unknown funder'} — {g['grant_name'] or ''}\n"
            f"  Amount: {g['amount'] or '—'} | Deadline: {g['deadline'] or '—'}\n"
            f"  {g['application_url']}"
        )
    return "\n".join(lines)


def build_wa_link(grants: list) -> str | None:
    """
    A wa.me click-to-chat link cannot send on its own — opening it only
    pre-fills the message; a human still has to tap Send in WhatsApp. This
    is a zero-credential fallback (surfaced in the email report) until
    Twilio/Meta Cloud API credentials are added for true automatic sending.
    """
    if not config.WHATSAPP_NUMBER:
        return None
    body = _build_message(grants)
    if not body:
        return None
    clean_number = config.WHATSAPP_NUMBER.replace("+", "").replace(" ", "")
    return f"https://wa.me/{clean_number}?text={urllib.parse.quote(body)}"


def send_report(grants: list):
    if not (config.WHATSAPP_NUMBER and config.TWILIO_ACCOUNT_SID and config.TWILIO_AUTH_TOKEN):
        link = build_wa_link(grants)
        if link:
            log.info("Twilio not configured — WhatsApp not auto-sent. Manual link: %s", link)
        else:
            log.info("WhatsApp not configured — skipping.")
        return

    body = _build_message(grants)
    if not body:
        return

    url = f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_ACCOUNT_SID}/Messages.json"
    resp = httpx.post(
        url,
        auth=(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN),
        data={
            "From": config.TWILIO_WHATSAPP_FROM,
            "To": f"whatsapp:{config.WHATSAPP_NUMBER}",
            "Body": body,
        },
        timeout=20,
    )
    if resp.status_code >= 400:
        log.error("Twilio WhatsApp send failed: %s %s", resp.status_code, resp.text)
    else:
        log.info("WhatsApp report sent to %s", config.WHATSAPP_NUMBER)
