"""
Honeypot validation rules.

Rules.md #5 requires: strict LOGGED vs DETECTED separation, validation rules
as separate named functions (never inline conditionals), each unit tested.

Every incoming honeypot hit is LOGGED regardless of outcome. Only a hit that
passes ALL validators below is promoted to DETECTED.
"""

from datetime import datetime, timezone

REQUIRED_FIELDS = ("site_id", "session_key", "field_name")


def is_well_formed(payload):
    """
    A legitimate honeypot hit must include which site it's for, an opaque
    session identifier, and which trap field/link was triggered.
    Returns (ok: bool, reason: str | None).
    """
    if not isinstance(payload, dict):
        return False, "payload_not_object"

    for field in REQUIRED_FIELDS:
        value = payload.get(field)
        if not value or not isinstance(value, str) or not value.strip():
            return False, f"missing_or_empty_{field}"

    return True, None


def is_duplicate_hit(last_detection_at, debounce_seconds, now=None):
    """
    A second honeypot hit from the SAME session within the debounce window
    is logged but not re-promoted to DETECTED — avoids one bot session
    inflating the detection count via rapid repeat requests.

    last_detection_at: datetime of the most recent DETECTED event for this
                        (user, session_key) pair, or None if none exists yet.
    """
    if last_detection_at is None:
        return False

    now = now or datetime.now(timezone.utc)
    if last_detection_at.tzinfo is None:
        last_detection_at = last_detection_at.replace(tzinfo=timezone.utc)

    elapsed = (now - last_detection_at).total_seconds()
    return elapsed < debounce_seconds


def decide_outcome(payload, last_detection_at, debounce_seconds, now=None):
    """
    Central decision function combining the validators above. Returns a
    tuple: (outcome: str, reason: str | None)
        outcome in {"detected", "malformed", "duplicate_debounced"}
    """
    well_formed, reason = is_well_formed(payload)
    if not well_formed:
        return "malformed", reason

    if is_duplicate_hit(last_detection_at, debounce_seconds, now=now):
        return "duplicate_debounced", "within_debounce_window"

    return "detected", None
