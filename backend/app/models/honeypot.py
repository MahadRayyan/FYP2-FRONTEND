from datetime import datetime, timezone

from app.extensions import db


def _now():
    return datetime.now(timezone.utc)


class HoneypotLog(db.Model):
    """
    EVERY incoming request to /api/honeypot, no exceptions — malformed,
    duplicate, or valid. This is the full audit trail. Rules.md #5: never
    conflate this with HoneypotDetection.
    """

    __tablename__ = "honeypot_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    session_key = db.Column(db.String(64), nullable=True, index=True)
    ip = db.Column(db.String(45), nullable=False)
    user_agent = db.Column(db.String(512), nullable=True)
    raw_payload = db.Column(db.Text, nullable=True)  # exact body received, for debugging/viva

    # Outcome of validation, always recorded even when rejected.
    # e.g. "detected", "malformed", "duplicate_debounced"
    outcome = db.Column(db.String(32), nullable=False)
    rejection_reason = db.Column(db.String(255), nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=_now, index=True)

    detection = db.relationship("HoneypotDetection", backref="source_log", uselist=False)


class HoneypotDetection(db.Model):
    """
    Only validated, CONFIRMED bot hits land here. Every row must trace back
    to its originating HoneypotLog (Rules.md #5: "traceable back to its
    original LOGGED entry via foreign key").
    """

    __tablename__ = "honeypot_detections"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    log_id = db.Column(db.Integer, db.ForeignKey("honeypot_logs.id"), nullable=False, unique=True)

    ip = db.Column(db.String(45), nullable=False)
    user_agent = db.Column(db.String(512), nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=_now, index=True)
