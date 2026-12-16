import random
import string
from datetime import datetime, timedelta, timezone

from werkzeug.security import generate_password_hash, check_password_hash


def generate_otp(length):
    """Numeric OTP, e.g. '482913'. Not cryptographically sensitive (short
    window, rate-limited attempts) — random is fine here, unlike auth tokens."""
    return "".join(random.choices(string.digits, k=length))


def hash_otp(code):
    return generate_password_hash(code)


def otp_matches(code, code_hash):
    if not code_hash:
        return False
    return check_password_hash(code_hash, code)


def expiry_from_now(minutes):
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


def is_expired(expires_at):
    if expires_at is None:
        return True
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) > expires_at


def seconds_since(dt):
    if dt is None:
        return float("inf")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds()
