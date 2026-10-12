import os
from dotenv import load_dotenv

load_dotenv()


def _env(name, default=None):
    return os.getenv(name, default)


NVIDIA_API_KEY = _env("NVIDIA_API_KEY")
NVIDIA_MODEL = _env("NVIDIA_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b")
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"

# Supports multiple comma-separated keys (TAVILY_API_KEYS=key1,key2,key3) so
# the system rotates to the next key once one hits its monthly quota/rate
# limit. TAVILY_API_KEY (singular) still works for a single key.
_raw_tavily = _env("TAVILY_API_KEYS") or _env("TAVILY_API_KEY", "")
TAVILY_API_KEYS = [k.strip() for k in _raw_tavily.split(",") if k.strip()]
TAVILY_API_KEY = TAVILY_API_KEYS[0] if TAVILY_API_KEYS else None  # back-compat

BRAVE_API_KEY = _env("BRAVE_API_KEY")

REPORT_EMAIL = _env("REPORT_EMAIL")
RESEND_API_KEY = _env("RESEND_API_KEY")
RESEND_FROM_EMAIL = _env("RESEND_FROM_EMAIL")
GMAIL_ADDRESS = _env("GMAIL_ADDRESS")
GMAIL_APP_PASSWORD = _env("GMAIL_APP_PASSWORD")

WHATSAPP_NUMBER = _env("WHATSAPP_NUMBER")
TWILIO_ACCOUNT_SID = _env("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = _env("TWILIO_AUTH_TOKEN")
TWILIO_WHATSAPP_FROM = _env("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")

MAX_QUERIES_PER_RUN = int(_env("MAX_QUERIES_PER_RUN", "28"))

# Render Cron Jobs have no persistent disk — a fresh container spins up for
# every run — so storage must be a real database, not a local SQLite file.
# Point this at a Postgres instance (Render's free tier works fine); its
# Internal Database URL is what Render gives you when you create one.
DATABASE_URL = _env("DATABASE_URL")


def validate():
    missing = []
    if not NVIDIA_API_KEY:
        missing.append("NVIDIA_API_KEY")
    if not TAVILY_API_KEYS:
        missing.append("TAVILY_API_KEY (or TAVILY_API_KEYS)")
    if not REPORT_EMAIL:
        missing.append("REPORT_EMAIL")
    if not RESEND_API_KEY and not (GMAIL_ADDRESS and GMAIL_APP_PASSWORD):
        missing.append("RESEND_API_KEY (or GMAIL_ADDRESS + GMAIL_APP_PASSWORD)")
    if not DATABASE_URL:
        missing.append("DATABASE_URL (a Postgres connection string)")
    if missing:
        raise RuntimeError(
            "Missing required configuration in .env: " + ", ".join(missing)
        )

    optional_off = []
    if not BRAVE_API_KEY:
        optional_off.append("Brave Search (using Tavily + DuckDuckGo-lite fallback only)")
    if not (WHATSAPP_NUMBER and TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN):
        optional_off.append("WhatsApp report (email-only for now)")
    return optional_off
