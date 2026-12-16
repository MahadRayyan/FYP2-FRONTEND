"""
Live version of ml/aggregates.py: statistics of EARLIER sessions from the
same IP on the same store in the previous 24 hours.

Mapping to the offline definition:
  * "session start" = sessions.started_at (dataset: collected_at)
  * duration         = session_behavior.duration_sec, falling back to the
                       FYP1 event span (last_seen_at - started_at)
  * scroll           = session_behavior.scroll_depth_pct (missing -> ignored)
  * pages            = sessions.page_count
"""
from datetime import timedelta, timezone

from app.models import SessionBehavior, TrackingSession

SHORT_SESSION_SEC = 5.0
MAX_ROWS = 500  # bound the query cost for a single, very busy IP


def _aware(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def ip_history(session):
    since = session.started_at - timedelta(hours=24)
    rows = (
        TrackingSession.query.outerjoin(SessionBehavior, SessionBehavior.session_id == TrackingSession.id)
        .with_entities(TrackingSession.started_at, TrackingSession.last_seen_at, TrackingSession.page_count,
                       SessionBehavior.duration_sec, SessionBehavior.scroll_depth_pct)
        .filter(TrackingSession.user_id == session.user_id,
                TrackingSession.ip == session.ip,
                TrackingSession.id != session.id,
                TrackingSession.started_at >= since,
                TrackingSession.started_at < session.started_at)
        .order_by(TrackingSession.started_at.desc())
        .limit(MAX_ROWS)
        .all()
    )
    return summarise(rows, session.started_at)


def summarise(rows, start=None):
    """rows: iterable of (started_at, last_seen_at, page_count, duration_sec, scroll)."""
    rows = list(rows)
    out = {"ip24_prior": float(len(rows)), "ip24_dur": None, "ip24_scr": None, "ip24_pg": None, "ip24_short": None,
           "ip1_prior": 0.0}
    if start is not None:
        hour_ago = _aware(start) - timedelta(hours=1)
        out["ip1_prior"] = float(sum(1 for r in rows if r[0] is not None and _aware(r[0]) >= hour_ago))
    if not rows:
        return out
    durs, scrolls, pages = [], [], []
    for started, last_seen, page_count, duration, scroll in rows:
        if duration is None and started is not None and last_seen is not None:
            duration = (_aware(last_seen) - _aware(started)).total_seconds()
        if duration is not None:
            durs.append(float(duration))
        if scroll is not None:
            scrolls.append(float(scroll))
        if page_count is not None:
            pages.append(float(page_count))
    if durs:
        out["ip24_dur"] = sum(durs) / len(durs)
        out["ip24_short"] = sum(1.0 for d in durs if d < SHORT_SESSION_SEC) / len(durs)
    if scrolls:
        out["ip24_scr"] = sum(scrolls) / len(scrolls)
    if pages:
        out["ip24_pg"] = sum(pages) / len(pages)
    return out
