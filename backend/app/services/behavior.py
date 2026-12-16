"""
FYP2: store the behavioural summary sent by embed.js (`type: "summary"`).

Everything from the browser is untrusted: each field is type-checked and
clamped to a plausible range before it is stored, and unknown fields are
ignored. Nothing personal is accepted (no form values, keystrokes or text).
"""
import hashlib
import hmac
from urllib.parse import urlparse

from flask import current_app

from app.extensions import db
from app.models import SessionBehavior


def _float(v, lo, hi):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    return max(lo, min(hi, f))


def _int(v, lo, hi):
    f = _float(v, lo, hi)
    return None if f is None else int(f)


def _bool(v):
    return v if isinstance(v, bool) else None


def _str(v, n):
    return v.strip()[:n] if isinstance(v, str) and v.strip() else None


def _domain(v):
    s = _str(v, 512)
    if not s:
        return None
    host = urlparse(s).hostname if "//" in s else s.split("/")[0]
    return (host or "").lower()[:255] or None


def _screen(v):
    s = _str(v, 16)
    if not s or "x" not in s:
        return None
    w, _, h = s.partition("x")
    if w.isdigit() and h.isdigit() and 0 < int(w) < 20000 and 0 < int(h) < 20000:
        return f"{int(w)}x{int(h)}"
    return None


def fingerprint_hash(site_id, fp):
    """Salted with a server secret and the site, so the same device can't be
    linked across different stores and the raw value is never stored."""
    fp = _str(fp, 128)
    if not fp:
        return None
    key = current_app.config["SECRET_KEY"].encode()
    return hmac.new(key, f"fp|{site_id}|{fp}".encode(), hashlib.sha256).hexdigest()[:32]


def apply_summary(user, session, metrics, token_status):
    m = metrics if isinstance(metrics, dict) else {}
    row = SessionBehavior.query.filter_by(session_id=session.id).first()
    if row is None:
        row = SessionBehavior(user_id=user.id, session_id=session.id)
        db.session.add(row)

    row.duration_sec = _float(m.get("duration_sec"), 0, 86400)
    row.scroll_depth_pct = _float(m.get("scroll_depth_pct"), 0, 100)
    row.pointer_moves = _int(m.get("pointer_moves"), 0, 1_000_000)
    row.pointer_straightness = _float(m.get("pointer_straightness"), 0, 1)
    row.first_click_delay_ms = _float(m.get("first_click_delay_ms"), 0, 86_400_000)
    row.click_interval_mean_ms = _float(m.get("click_interval_mean_ms"), 0, 86_400_000)
    row.click_interval_cv = _float(m.get("click_interval_cv"), 0, 100)
    row.rage_clicks = _int(m.get("rage_clicks"), 0, 100_000)
    row.dead_clicks = _int(m.get("dead_clicks"), 0, 100_000)
    row.js_errors = _int(m.get("js_errors"), 0, 100_000)
    row.screen_res = _screen(m.get("screen_res"))
    row.language = _str(m.get("language"), 16)
    row.local_hour = _int(m.get("local_hour"), 0, 23)
    row.day_of_week = _int(m.get("day_of_week"), 0, 6)
    row.is_returning = _bool(m.get("is_returning"))
    row.landing_page_long = _bool(m.get("landing_page_long"))
    row.referrer_domain = _domain(m.get("referrer"))
    row.utm_medium = _str(m.get("utm_medium"), 64)
    row.gclid_present = _bool(m.get("gclid"))
    row.fbclid_present = _bool(m.get("fbclid"))
    row.fp_hash = fingerprint_hash(user.site_id, m.get("fp"))
    row.token_status = token_status
    db.session.flush()
    return row
