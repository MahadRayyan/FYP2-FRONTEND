"""
FYP2 tables. All NEW tables, so `db.create_all()` (FYP1 has no migration
tool) adds them to the existing Postgres database on the next start without
touching any FYP1 table or column (Rules.md #2).
"""
from datetime import datetime, timezone

from app.extensions import db


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


class SessionBehavior(db.Model):
    """Behavioural summary sent by the FYP2 tracker (type "summary" on
    /api/event). One row per FYP1 session; latest snapshot wins. Contains no
    personal data: no names, no form contents, no keystrokes, no raw
    fingerprint (only a salted hash)."""

    __tablename__ = "session_behavior"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id"), nullable=False, unique=True)

    duration_sec = db.Column(db.Float, nullable=True)
    scroll_depth_pct = db.Column(db.Float, nullable=True)
    pointer_moves = db.Column(db.Integer, nullable=True)
    pointer_straightness = db.Column(db.Float, nullable=True)
    first_click_delay_ms = db.Column(db.Float, nullable=True)
    click_interval_mean_ms = db.Column(db.Float, nullable=True)
    click_interval_cv = db.Column(db.Float, nullable=True)
    rage_clicks = db.Column(db.Integer, nullable=True)
    dead_clicks = db.Column(db.Integer, nullable=True)
    js_errors = db.Column(db.Integer, nullable=True)

    screen_res = db.Column(db.String(16), nullable=True)
    language = db.Column(db.String(16), nullable=True)
    local_hour = db.Column(db.Integer, nullable=True)
    day_of_week = db.Column(db.Integer, nullable=True)
    is_returning = db.Column(db.Boolean, nullable=True)
    landing_page_long = db.Column(db.Boolean, nullable=True)
    referrer_domain = db.Column(db.String(255), nullable=True)
    utm_medium = db.Column(db.String(64), nullable=True)
    gclid_present = db.Column(db.Boolean, nullable=True)
    fbclid_present = db.Column(db.Boolean, nullable=True)

    # PRD objective 5: device fingerprint for better visitor counting
    # (shared-WiFi undercount). Stored only as HMAC(server secret, site, fp).
    fp_hash = db.Column(db.String(32), nullable=True, index=True)
    token_status = db.Column(db.String(32), nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=_now)
    updated_at = db.Column(db.DateTime, nullable=False, default=_now, onupdate=_now, index=True)


class MlScore(db.Model):
    """Phase 4: the model's verdict for a session. ADDITIVE — the FYP1
    legit/suspicious/bot label on traffic_events is never changed by this."""

    __tablename__ = "ml_scores"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id"), nullable=False, unique=True)

    risk_score = db.Column(db.Integer, nullable=False)  # 0-100
    tier = db.Column(db.String(8), nullable=False)  # low | medium | high
    predicted_label = db.Column(db.String(16), nullable=False)  # legit|suspicious|probable_bot|bot
    probabilities = db.Column(db.Text, nullable=True)  # JSON
    top_signals = db.Column(db.Text, nullable=True)  # JSON list, for the dashboard
    model_version = db.Column(db.String(64), nullable=False)

    scored_at = db.Column(db.DateTime, nullable=False, default=_now, onupdate=_now, index=True)

    def to_dict(self):
        import json

        return {
            "riskScore": self.risk_score,
            "tier": self.tier,
            "predictedLabel": self.predicted_label,
            "probabilities": json.loads(self.probabilities) if self.probabilities else None,
            "topSignals": json.loads(self.top_signals) if self.top_signals else [],
            "modelVersion": self.model_version,
            "scoredAt": _iso(self.scored_at),
        }


class AdPlatformConnection(db.Model):
    """Phase 5: one row per (store owner, platform) they chose to connect
    (Design.md §5 — explicit OAuth consent, separate per platform)."""

    __tablename__ = "ad_platform_connections"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    platform = db.Column(db.String(16), nullable=False)  # google_ads | meta
    mode = db.Column(db.String(8), nullable=False)  # mock | sandbox | live
    status = db.Column(db.String(16), nullable=False, default="connected")

    account_id = db.Column(db.String(64), nullable=True)  # Google customer id / Meta ad account id
    config_json = db.Column(db.Text, nullable=True)  # campaign ids, pixel id, ad set ids, ...
    token_encrypted = db.Column(db.Text, nullable=True)  # Fernet-encrypted refresh/long-lived token
    token_expires_at = db.Column(db.DateTime, nullable=True)

    connected_at = db.Column(db.DateTime, nullable=False, default=_now)
    updated_at = db.Column(db.DateTime, nullable=False, default=_now, onupdate=_now)

    __table_args__ = (db.UniqueConstraint("user_id", "platform", name="uq_user_platform"),)

    def config(self):
        import json

        return json.loads(self.config_json) if self.config_json else {}

    def to_dict(self):
        return {
            "platform": self.platform,
            "mode": self.mode,
            "status": self.status,
            "accountId": self.account_id,
            "config": self.config(),
            "hasToken": bool(self.token_encrypted),
            "connectedAt": _iso(self.connected_at),
        }


class AdExclusionAttempt(db.Model):
    """Audit log: EVERY exclusion attempt, whatever the outcome (Design.md §5,
    mirroring FYP1's honeypot_logs). Never stores tokens or secrets."""

    __tablename__ = "ad_exclusion_attempts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    platform = db.Column(db.String(16), nullable=False)
    mode = db.Column(db.String(8), nullable=False)
    honeypot_detection_id = db.Column(db.Integer, db.ForeignKey("honeypot_detections.id"), nullable=True)
    ip = db.Column(db.String(45), nullable=False)
    trigger = db.Column(db.String(32), nullable=False, default="honeypot_detection")

    # success | mock_success | failed | skipped
    status = db.Column(db.String(16), nullable=False)
    detail = db.Column(db.String(255), nullable=True)
    request_summary = db.Column(db.Text, nullable=True)
    response_excerpt = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=_now, index=True)

    def to_dict(self):
        return {
            "id": self.id,
            "platform": self.platform,
            "mode": self.mode,
            "ip": self.ip,
            "trigger": self.trigger,
            "status": self.status,
            "detail": self.detail,
            "honeypotDetectionId": self.honeypot_detection_id,
            "createdAt": _iso(self.created_at),
        }


class AlertSettings(db.Model):
    """Per-store attack-alert preferences (FYP2 addition, zero-cost alerts
    via self-hosted n8n -> WhatsApp/Telegram). The store owner's own contact
    details only; no visitor data is involved."""

    __tablename__ = "alert_settings"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)
    enabled = db.Column(db.Boolean, nullable=False, default=False)
    channel = db.Column(db.String(16), nullable=False, default="telegram")  # telegram | whatsapp

    whatsapp_phone = db.Column(db.String(20), nullable=True)
    callmebot_apikey_encrypted = db.Column(db.Text, nullable=True)
    telegram_chat_id = db.Column(db.String(32), nullable=True)

    honeypot_threshold = db.Column(db.Integer, nullable=False, default=5)
    ml_high_threshold = db.Column(db.Integer, nullable=False, default=20)
    window_minutes = db.Column(db.Integer, nullable=False, default=10)
    cooldown_minutes = db.Column(db.Integer, nullable=False, default=30)
    last_alert_at = db.Column(db.DateTime, nullable=True)
    # Weekly PDF fraud report, emailed by the self-hosted n8n workflow.
    weekly_report_enabled = db.Column(db.Boolean, nullable=False, default=False)

    updated_at = db.Column(db.DateTime, nullable=False, default=_now, onupdate=_now)

    def to_dict(self):
        phone = self.whatsapp_phone or ""
        return {
            "enabled": self.enabled,
            "channel": self.channel,
            # never echo the full phone number or the API key back
            "whatsappPhoneMasked": (phone[:4] + "•••" + phone[-3:]) if len(phone) > 7 else (phone and "•••"),
            "hasCallmebotKey": bool(self.callmebot_apikey_encrypted),
            "telegramChatId": self.telegram_chat_id,
            "honeypotThreshold": self.honeypot_threshold,
            "mlHighThreshold": self.ml_high_threshold,
            "windowMinutes": self.window_minutes,
            "cooldownMinutes": self.cooldown_minutes,
            "lastAlertAt": _iso(self.last_alert_at),
            "weeklyReportEnabled": bool(self.weekly_report_enabled),
        }


class AlertEvent(db.Model):
    """Audit log of every alert the system decided to send (or test)."""

    __tablename__ = "alert_events"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    kind = db.Column(db.String(32), nullable=False)  # honeypot_spike | ml_high_risk_spike | test
    channel = db.Column(db.String(16), nullable=False)
    transport = db.Column(db.String(16), nullable=False)  # n8n | direct | log
    status = db.Column(db.String(16), nullable=False)  # sent | failed | logged
    detail = db.Column(db.String(255), nullable=True)
    honeypot_count = db.Column(db.Integer, nullable=True)
    ml_high_count = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_now, index=True)

    def to_dict(self):
        return {"id": self.id, "kind": self.kind, "channel": self.channel, "transport": self.transport,
                "status": self.status, "detail": self.detail, "honeypotCount": self.honeypot_count,
                "mlHighCount": self.ml_high_count, "createdAt": _iso(self.created_at)}


class BlockedDevice(db.Model):
    """FYP2 (PRD objective 5): a device fingerprint blocked alongside its IP
    after a honeypot-confirmed detection. Lets AdShield keep ignoring a bot
    that rotates IPs but keeps the same browser. The FYP1 IP blocklist is
    unchanged; this is an extra check."""

    __tablename__ = "blocked_devices"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    fp_hash = db.Column(db.String(32), nullable=False)
    reason = db.Column(db.String(32), nullable=False, default="auto_honeypot")
    honeypot_detection_id = db.Column(db.Integer, db.ForeignKey("honeypot_detections.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=_now)

    __table_args__ = (db.UniqueConstraint("user_id", "fp_hash", name="uq_user_blocked_device"),)

    def to_dict(self):
        return {"id": self.id, "fpHash": self.fp_hash[:8] + "…", "reason": self.reason, "createdAt": _iso(self.created_at)}
