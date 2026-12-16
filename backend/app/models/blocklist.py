from datetime import datetime, timezone

from app.extensions import db


def _now():
    return datetime.now(timezone.utc)


class BlockedIP(db.Model):
    """
    An IP that this client has chosen (or the system has automatically
    decided) to stop counting/processing further traffic from.

    Scope note: this cannot prevent a visitor from browsing the client's
    actual website — we don't run their site, we're just an embedded
    script. What this DOES do: once blocked, further /api/event and
    /api/honeypot hits from this (user, ip) pair are rejected at our
    backend instead of being processed into their fraud data. Real IP
    exclusion at the ad-platform level (Google Ads API) is FYP2 scope
    per the original proposal — this is the FYP1-appropriate equivalent
    within what we actually control.
    """

    __tablename__ = "blocked_ips"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    ip = db.Column(db.String(45), nullable=False)
    # "manual" (project owner/client explicitly blocked it) or
    # "auto_honeypot" (system auto-blocked after a confirmed bot detection)
    reason = db.Column(db.String(32), nullable=False)
    honeypot_detection_id = db.Column(db.Integer, db.ForeignKey("honeypot_detections.id"), nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=_now)

    __table_args__ = (db.UniqueConstraint("user_id", "ip", name="uq_user_blocked_ip"),)

    def to_dict(self):
        return {
            "id": self.id,
            "ip": self.ip,
            "reason": self.reason,
            "created_at": self.created_at.replace(tzinfo=timezone.utc).isoformat(),
        }
