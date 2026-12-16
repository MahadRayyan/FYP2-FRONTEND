from datetime import datetime, timezone

from app.extensions import db


def _now():
    return datetime.now(timezone.utc)


class TrackingSession(db.Model):
    """Phase 2 — one row per visitor session captured by embed.js."""

    __tablename__ = "sessions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    session_key = db.Column(db.String(64), nullable=False, index=True)  # client-generated, opaque
    ip = db.Column(db.String(45), nullable=False)  # resolved server-side, never trusted from client
    user_agent = db.Column(db.String(512), nullable=True)
    browser = db.Column(db.String(64), nullable=True)
    os = db.Column(db.String(64), nullable=True)

    started_at = db.Column(db.DateTime, nullable=False, default=_now)
    last_seen_at = db.Column(db.DateTime, nullable=False, default=_now)
    click_count = db.Column(db.Integer, nullable=False, default=0)
    page_count = db.Column(db.Integer, nullable=False, default=0)

    events = db.relationship("TrafficEvent", backref="session", lazy="dynamic")

    __table_args__ = (db.UniqueConstraint("user_id", "session_key", name="uq_user_session"),)


class TrafficEvent(db.Model):
    """
    Presentation-layer feed the dashboard reads (`/api/dashboard/events`,
    `new_event` socket push). label is one of legit / suspicious / bot.

    'bot' rows are always created FROM a confirmed HoneypotDetection (see
    honeypot.py) — never written directly — so the LOGGED-vs-DETECTED
    separation required by Rules.md #5 is preserved upstream; this table
    is just the unified view for the UI.
    'suspicious' is assigned by simple, documented rule-based heuristics
    (see services/scoring.py) — NOT a model, per Rules.md's no-ML-in-FYP1
    constraint.
    """

    __tablename__ = "traffic_events"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("sessions.id"), nullable=True, index=True)
    honeypot_detection_id = db.Column(db.Integer, db.ForeignKey("honeypot_detections.id"), nullable=True)

    label = db.Column(db.String(16), nullable=False, default="legit")  # legit | suspicious | bot
    type = db.Column(db.String(16), nullable=False, default="pageview")  # pageview | click | honeypot

    url = db.Column(db.String(1024), nullable=True)
    ip = db.Column(db.String(45), nullable=False)
    browser = db.Column(db.String(64), nullable=True)
    os = db.Column(db.String(64), nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=_now, index=True)

    def to_dict(self):
        return {
            "id": self.id,
            "label": self.label,
            "type": self.type,
            "url": self.url,
            "ip": self.ip,
            "device": {"browser": self.browser, "os": self.os},
            "created_at": self.created_at.replace(tzinfo=timezone.utc).isoformat(),
            "sessionId": self.session_id,  # FYP2 (additive): lets the UI attach ML scores
        }
