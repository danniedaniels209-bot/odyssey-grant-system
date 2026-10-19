import os
from datetime import datetime, timezone

from flask import Flask, render_template_string

from storage import db

app = Flask(__name__)
db.init_db()

CATEGORY_EMOJI = {
    "Perfect Fit": "🔴",
    "Good Fit": "🟠",
    "Worth a Look": "🟡",
    "Poor Fit": "⚪",
}

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Odyssey Grant Intelligence</title>
<style>
  :root { color-scheme: light; }
  body {
    font-family: 'Nunito', -apple-system, Segoe UI, Arial, sans-serif;
    background: #FDF8F3; color: #1A1A2E; margin: 0; padding: 24px 16px;
  }
  .wrap { max-width: 960px; margin: 0 auto; }
  h1 { margin-bottom: 4px; }
  .eyebrow { color: #F26522; font-weight: 700; letter-spacing: 0.08em; font-size: 12px; text-transform: uppercase; }
  .sub { color: #555; margin-bottom: 8px; }
  .status { display: inline-block; padding: 4px 10px; border-radius: 12px; font-size: 13px; margin-bottom: 24px; }
  .status.ok { background: #e6f4ea; color: #1e7e34; }
  .status.warn { background: #fff1e9; color: #F26522; }
  table { width: 100%; border-collapse: collapse; background: #fff; border-radius: 8px; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.06); }
  th, td { padding: 12px 10px; text-align: left; border-bottom: 1px solid #E8DDD0; font-size: 14px; }
  th { background: #FFF1E9; color: #1A1A2E; }
  tr:last-child td { border-bottom: none; }
  a { color: #F26522; text-decoration: none; font-weight: 600; }
  a:hover { text-decoration: underline; }
  .empty { padding: 32px; text-align: center; color: #777; }
  .footer { margin-top: 24px; color: #999; font-size: 12px; }
  @media (max-width: 640px) {
    table, thead, tbody, th, td, tr { display: block; }
    thead { display: none; }
    tr { background: #fff; border-radius: 8px; margin-bottom: 12px; padding: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.06); }
    td { border-bottom: none; padding: 6px 10px; }
    td:before { content: attr(data-label); font-weight: 700; display: block; font-size: 11px; color: #999; text-transform: uppercase; }
  }
</style>
</head>
<body>
<div class="wrap">
  <div class="eyebrow">Odyssey Educational Foundation</div>
  <h1>Grant Intelligence</h1>
  <p class="sub">Automated daily search for grants AND awards across banks, embassies, foundations, and corporate CSR programs worldwide — pre-filtered for Nigeria/Africa eligibility.</p>
  <span class="status {{ 'ok' if status_ok else 'warn' }}">
    {{ 'Last run: ' + last_run_display if last_run_display else 'No runs yet' }}
  </span>

  <table>
    <thead>
      <tr><th>Fit</th><th>Type</th><th>Funder / Grant</th><th>Amount</th><th>Deadline</th><th>Enquiries</th><th>Sent</th><th>Link</th></tr>
    </thead>
    <tbody>
    {% for g in history %}
      <tr>
        <td data-label="Fit">{{ category_emoji.get(g.category, '') }} {{ g.category or '' }} ({{ g.fit_score }})</td>
        <td data-label="Type">{{ '🏆 Award' if g.opportunity_type == 'award' else '💰 Grant' }}</td>
        <td data-label="Funder / Grant">{{ g.funder or '' }}<br><span style="color:#777">{{ g.grant_name or '' }}</span></td>
        <td data-label="Amount">{{ g.amount or '—' }} {{ g.currency or '' }}</td>
        <td data-label="Deadline">{{ g.deadline or '—' }}</td>
        <td data-label="Enquiries">{{ g.enquiry_contact or '—' }}</td>
        <td data-label="Sent">{{ g.sent_at }}</td>
        <td data-label="Link"><a href="{{ g.application_url }}" target="_blank" rel="noopener">Apply</a></td>
      </tr>
    {% else %}
      <tr><td class="empty" colspan="8">No grants or awards reported yet. The daily sweep runs automatically every morning — check back soon, or see the latest email report.</td></tr>
    {% endfor %}
    </tbody>
  </table>

  <div class="footer">Updated automatically every day. Searches banks, telecoms, embassies, foundations, and corporate CSR programs in Nigeria and worldwide.</div>
</div>
</body>
</html>"""


@app.route("/")
def index():
    history = db.get_recent_history(limit=300)
    runs = db.get_recent_runs(limit=1)

    last_run_display = None
    status_ok = True
    if runs:
        last = runs[0]
        last_run_display = f"{last['run_date']} ({last['status']})"
        status_ok = last["status"] == "ok"

    return render_template_string(
        PAGE, history=history, category_emoji=CATEGORY_EMOJI,
        last_run_display=last_run_display, status_ok=status_ok,
    )


@app.route("/health")
def health():
    return {"status": "ok", "time": datetime.now(timezone.utc).isoformat()}


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
