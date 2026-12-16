import os
from datetime import timedelta


def _bool(value, default=False):
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


class Config:
    """
    Central config, populated from environment variables (see .env.example).
    Nothing here should be hardcoded per-environment — that's what .env is for.
    """

    APP_ENV = os.environ.get("APP_ENV", "development")
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-not-for-production")

    # --- Database ---
    # Scope change (explicit, deliberate — see Memory.md "MySQL -> Postgres
    # switch"): originally MySQL-only per Rules.md #2 / the PRD. Switched to
    # Postgres to use Render's free managed database, since Render has no
    # free MySQL option. Flagged clearly, not done silently — if your report
    # or viva claims "MySQL" per the original PRD, say plainly it was later
    # changed to Postgres for deployment reasons, don't gloss over it.
    # For local sandbox testing where no Postgres server is available,
    # TestConfig (sqlite) is used instead — see README.md "Running tests".
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg2://adshield_user:password@localhost:5432/adshield_db",
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # --- JWT ---
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "dev-jwt-secret-not-for-production")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=24)
    JWT_TOKEN_LOCATION = ["headers"]

    # --- CORS ---
    FRONTEND_ORIGIN = os.environ.get("FRONTEND_ORIGIN", "http://127.0.0.1:5173")

    # The address customers' tracking snippets should point to. Set this to
    # your current Cloudflare Tunnel / ngrok / real domain URL. If unset,
    # falls back to whatever host the dashboard request came in on (usually
    # 127.0.0.1:5000) — fine for solo local testing, but WRONG for real
    # customers, since it won't reflect your public tunnel URL. Must be
    # updated every time a quick-tunnel URL changes (they're not permanent)
    # — a real deployment (see README.md) removes this problem entirely.
    PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/") or None

    # --- Mail ---
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "smtp.gmail.com")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", 587))
    MAIL_USE_TLS = _bool(os.environ.get("MAIL_USE_TLS"), True)
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME") or None
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD") or None
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER", "AdShield AI <no-reply@adshield.ai>")
    # If no SMTP creds are configured, we never attempt a real send — the
    # OTP is logged to console instead (see services/email_service.py).
    MAIL_CONFIGURED = bool(MAIL_USERNAME and MAIL_PASSWORD)

    # --- OTP ---
    OTP_LENGTH = int(os.environ.get("OTP_LENGTH", 6))
    OTP_EXPIRY_MINUTES = int(os.environ.get("OTP_EXPIRY_MINUTES", 10))
    OTP_MAX_ATTEMPTS = int(os.environ.get("OTP_MAX_ATTEMPTS", 5))
    OTP_RESEND_COOLDOWN_SECONDS = int(os.environ.get("OTP_RESEND_COOLDOWN_SECONDS", 30))

    # DEV ONLY — must be false before submission. Echoes the OTP in API
    # responses so the frontend can display it without real email delivery.
    EXPOSE_DEV_OTP = _bool(os.environ.get("EXPOSE_DEV_OTP"), default=(APP_ENV == "development"))

    # --- Honeypot ---
    HONEYPOT_DEBOUNCE_SECONDS = int(os.environ.get("HONEYPOT_DEBOUNCE_SECONDS", 30))

    # --- Fraud budget-saved estimate (simple, documented heuristic — NOT ML) ---
    ASSUMED_CPC_USD = float(os.environ.get("ASSUMED_CPC_USD", 0.75))

    # ======================================================================
    # FYP2 additions (all optional; defaults keep FYP1 behaviour working)
    # ======================================================================

    # --- Phase 6: request hardening ---
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH", 64 * 1024))
    # Client-IP resolution (services/request_utils.py). Cloudflare edge
    # ranges are trusted as proxies by default because Render sits behind
    # Cloudflare; add any other proxy/CDN ranges here (comma-separated CIDRs).
    TRUST_CLOUDFLARE = _bool(os.environ.get("TRUST_CLOUDFLARE"), True)
    TRUSTED_PROXY_CIDRS = os.environ.get("TRUSTED_PROXY_CIDRS", "")
    # Diagnostic endpoint that echoes how the client IP was resolved. OFF by
    # default; switch on briefly after deploying to confirm the proxy chain.
    DEBUG_IP_ENDPOINT = _bool(os.environ.get("DEBUG_IP_ENDPOINT"), False)
    FORCE_HTTPS = _bool(os.environ.get("FORCE_HTTPS"), APP_ENV == "production")

    # Rate limiting (Flask-Limiter). memory:// is per-process, which is fine
    # for the single eventlet worker in the Procfile; use redis://... if the
    # app is ever scaled to several workers.
    RATELIMIT_ENABLED = _bool(os.environ.get("RATELIMIT_ENABLED"), True)
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_EVENT_PER_IP = os.environ.get("RATELIMIT_EVENT_PER_IP", "120 per minute")
    RATELIMIT_EVENT_PER_SITE = os.environ.get("RATELIMIT_EVENT_PER_SITE", "3000 per minute")
    RATELIMIT_HONEYPOT_PER_IP = os.environ.get("RATELIMIT_HONEYPOT_PER_IP", "10 per minute")
    RATELIMIT_HONEYPOT_PER_SITE = os.environ.get("RATELIMIT_HONEYPOT_PER_SITE", "300 per minute")
    RATELIMIT_TOKEN_PER_IP = os.environ.get("RATELIMIT_TOKEN_PER_IP", "30 per minute")
    RATELIMIT_LOGIN_PER_IP = os.environ.get("RATELIMIT_LOGIN_PER_IP", "10 per minute")

    # Signed ingestion tokens (services/ingest_token.py, Design.md §7.3).
    #   off     — not issued or checked (FYP1 behaviour)
    #   soft    — issued and checked; failures are recorded but the request
    #             is still processed (transition period for cached scripts)
    #   enforce — events/honeypot hits without a valid token are rejected
    #             (honeypot hits are still LOGGED, never DETECTED)
    INGEST_TOKEN_MODE = os.environ.get("INGEST_TOKEN_MODE", "soft").strip().lower()
    INGEST_TOKEN_SECRET = os.environ.get("INGEST_TOKEN_SECRET") or None
    INGEST_TOKEN_TTL_SECONDS = int(os.environ.get("INGEST_TOKEN_TTL_SECONDS", 2 * 3600))

    # Device-fingerprint blocking alongside IP blocking (PRD objective 5).
    # Open-source FingerprintJS ids can collide for identical phones, so a
    # store owner can switch this off; IP blocking is unaffected either way.
    DEVICE_BLOCKING = _bool(os.environ.get("DEVICE_BLOCKING"), True)

    # --- Phase 4: ML risk score ---
    ML_ENABLED = _bool(os.environ.get("ML_ENABLED"), True)
    ML_MODEL_DIR = os.environ.get("ML_MODEL_DIR") or os.path.join(os.path.dirname(__file__), "ml", "artifacts")
    # The model is trained on class-balanced data; correct its probabilities
    # to realistic class shares before showing them (prior-shift correction).
    ML_PRIOR_CORRECTION = _bool(os.environ.get("ML_PRIOR_CORRECTION"), True)

    # --- Phase 5: ad-platform exclusions ---
    #   mock    — no network calls; every attempt is audited as it would be sent
    #   sandbox — real APIs, test accounts (Google Ads test account,
    #             Meta Conversions API test_event_code)
    #   live    — real APIs, real accounts
    AD_PLATFORM_MODE = os.environ.get("AD_PLATFORM_MODE", "mock").strip().lower()
    AD_DISPATCH_ASYNC = _bool(os.environ.get("AD_DISPATCH_ASYNC"), True)
    AD_TOKEN_ENCRYPTION_KEY = os.environ.get("AD_TOKEN_ENCRYPTION_KEY") or None
    PUBLIC_API_URL = os.environ.get("PUBLIC_API_URL", "").rstrip("/") or None

    GOOGLE_ADS_API_VERSION = os.environ.get("GOOGLE_ADS_API_VERSION", "v26")
    GOOGLE_ADS_DEVELOPER_TOKEN = os.environ.get("GOOGLE_ADS_DEVELOPER_TOKEN") or None
    GOOGLE_OAUTH_CLIENT_ID = os.environ.get("GOOGLE_OAUTH_CLIENT_ID") or None
    GOOGLE_OAUTH_CLIENT_SECRET = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET") or None

    META_GRAPH_API_VERSION = os.environ.get("META_GRAPH_API_VERSION", "v26.0")
    META_APP_ID = os.environ.get("META_APP_ID") or None
    META_APP_SECRET = os.environ.get("META_APP_SECRET") or None
    META_TEST_EVENT_CODE = os.environ.get("META_TEST_EVENT_CODE") or None

    # --- Attack alerts (zero-cost: self-hosted n8n -> WhatsApp/Telegram) ---
    #   n8n    — POST a signed JSON alert to N8N_WEBHOOK_URL (recommended;
    #            workflow in integrations/n8n/adshield-attack-alerts.json)
    #   direct — the back end calls CallMeBot / the Telegram Bot API itself
    #            (no n8n host needed)
    #   log    — only write the alert to the audit table and server log
    ALERT_TRANSPORT = os.environ.get("ALERT_TRANSPORT", "log").strip().lower()
    N8N_WEBHOOK_URL = os.environ.get("N8N_WEBHOOK_URL") or None
    N8N_WEBHOOK_SECRET = os.environ.get("N8N_WEBHOOK_SECRET") or None
    TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or None  # direct mode only
    ALERT_DASHBOARD_URL = os.environ.get("ALERT_DASHBOARD_URL") or None
    # Shared key the n8n weekly-report workflow sends as X-AdShield-Key.
    # Unset = the /api/internal/* endpoints return 404.
    N8N_INTERNAL_API_KEY = os.environ.get("N8N_INTERNAL_API_KEY") or None


class TestConfig(Config):
    """Used only by pytest — see tests/conftest.py. SQLite in-memory so the
    test suite runs anywhere without a Postgres server."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    MAIL_CONFIGURED = False
    EXPOSE_DEV_OTP = True
    RATELIMIT_ENABLED = False  # rate-limit tests switch it on explicitly
    AD_PLATFORM_MODE = "mock"
    AD_DISPATCH_ASYNC = False
    FORCE_HTTPS = False
    INGEST_TOKEN_SECRET = "test-ingest-secret"
    ALERT_TRANSPORT = "log"
