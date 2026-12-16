import uuid
from datetime import datetime, timezone

from werkzeug.security import generate_password_hash, check_password_hash

from app.extensions import db


def _now():
    return datetime.now(timezone.utc)


def _short_id():
    # Used as the public site_id embedded in the tracking snippet — short,
    # opaque, safe to expose client-side (unlike the internal user.id).
    return uuid.uuid4().hex[:12]


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    site_id = db.Column(db.String(32), unique=True, nullable=False, default=_short_id, index=True)

    store_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    platform = db.Column(db.String(32), nullable=False, default="Other")

    email_verified = db.Column(db.Boolean, nullable=False, default=False)

    # --- OTP verification state ---
    # NOTE: docs (PRD/Phases/Rules.md) originally specified a link+token
    # verification flow. The already-built frontend implements OTP-code
    # verification instead (VerifyOtp.jsx, /verify-otp, /resend-otp) and
    # Rules.md says the frontend is not to be touched — so the backend
    # matches the frontend. Logged in Memory.md as a locked-in deviation.
    otp_code_hash = db.Column(db.String(255), nullable=True)
    otp_expires_at = db.Column(db.DateTime, nullable=True)
    otp_attempts = db.Column(db.Integer, nullable=False, default=0)
    otp_last_sent_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=_now)
    updated_at = db.Column(db.DateTime, nullable=False, default=_now, onupdate=_now)

    events = db.relationship("TrafficEvent", backref="user", lazy="dynamic", cascade="all, delete-orphan")
    honeypot_logs = db.relationship("HoneypotLog", backref="user", lazy="dynamic", cascade="all, delete-orphan")

    # ---- password ----
    def set_password(self, raw_password):
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password):
        return check_password_hash(self.password_hash, raw_password)

    # ---- serialization ----
    def to_public_dict(self):
        """Shape expected by frontend's session object (api.js setSession
        spreads `user` alongside accessToken; useLiveTraffic reads
        session.siteId; Dashboard/Topbar read session.storeName/platform)."""
        return {
            "id": self.id,
            "siteId": self.site_id,
            "storeName": self.store_name,
            "email": self.email,
            "platform": self.platform,
        }

    def __repr__(self):
        return f"<User {self.email} verified={self.email_verified}>"
