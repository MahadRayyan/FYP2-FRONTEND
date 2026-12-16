"""
FYP2: attack map data, weekly PDF report, and the two internal endpoints the
self-hosted n8n weekly-report workflow calls.

Internal endpoints authenticate with a shared key (X-AdShield-Key header =
N8N_INTERNAL_API_KEY). They are disabled (404) when the key isn't set.
"""
import hmac
from datetime import datetime, timedelta, timezone

from flask import Blueprint, Response, abort, current_app, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models import AlertSettings, TrafficEvent, User
from app.services import geo
from app.services.weekly_report import weekly_pdf

reports_bp = Blueprint("reports", __name__)

MAX_MAP_EVENTS = 5000


def _user():
    return db.session.get(User, int(get_jwt_identity()))


@reports_bp.get("/api/dashboard/geo")
@jwt_required()
def attack_map():
    """Events of the last N hours grouped by approximate location."""
    user = _user()
    hours = max(1, min(request.args.get("hours", 24, type=int) or 24, 168))
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = (TrafficEvent.query.filter(TrafficEvent.user_id == user.id, TrafficEvent.created_at >= since)
            .order_by(TrafficEvent.created_at.desc()).limit(MAX_MAP_EVENTS).all())
    points = {}
    for e in rows:
        g = geo.lookup(e.ip)
        if not g:
            continue
        key = (g["lat"], g["lon"])
        p = points.setdefault(key, {"lat": g["lat"], "lon": g["lon"], "country": g["country"], "city": g["city"],
                                    "legit": 0, "suspicious": 0, "bot": 0, "lastSeen": None})
        p[e.label] = p.get(e.label, 0) + 1
        ts = e.created_at.replace(tzinfo=timezone.utc).isoformat()
        p["lastSeen"] = max(p["lastSeen"] or ts, ts)
    return jsonify({"geoAvailable": geo.available(), "hours": hours, "points": list(points.values()),
                    "attribution": "IP geolocation: GeoLite2 by MaxMind"}), 200


@reports_bp.get("/api/dashboard/report/weekly.pdf")
@jwt_required()
def weekly_report_pdf():
    user = _user()
    pdf = weekly_pdf(user)
    return Response(pdf, mimetype="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="adshield-weekly-{datetime.now(timezone.utc):%Y-%m-%d}.pdf"'})


# ---- internal (n8n) -----------------------------------------------------------

def _require_internal_key():
    expected = current_app.config.get("N8N_INTERNAL_API_KEY")
    if not expected:
        abort(404)
    if not hmac.compare_digest(request.headers.get("X-AdShield-Key", ""), expected):
        abort(401)


@reports_bp.get("/api/internal/weekly-report/recipients")
def report_recipients():
    _require_internal_key()
    rows = (db.session.query(User).join(AlertSettings, AlertSettings.user_id == User.id)
            .filter(AlertSettings.weekly_report_enabled.is_(True)).all())
    return jsonify({"recipients": [{"siteId": u.site_id, "storeName": u.store_name, "email": u.email} for u in rows]}), 200


@reports_bp.get("/api/internal/weekly-report/<site_id>.pdf")
def report_for_site(site_id):
    _require_internal_key()
    user = User.query.filter_by(site_id=site_id).first()
    settings = AlertSettings.query.filter_by(user_id=user.id).first() if user else None
    if user is None or settings is None or not settings.weekly_report_enabled:
        abort(404)
    return Response(weekly_pdf(user), mimetype="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="adshield-weekly-{site_id}.pdf"'})
