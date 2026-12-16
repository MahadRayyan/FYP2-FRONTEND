import ipaddress
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, current_app, request
from flask_jwt_extended import jwt_required, get_jwt_identity

from app.extensions import db
from app.models import User, TrafficEvent, BlockedIP, MlScore, SessionBehavior
from app.services.scoring import estimate_budget_saved
from app.services.blocklist_service import block_ip

dashboard_bp = Blueprint("dashboard", __name__)


def _current_user():
    """All endpoints below require a valid, verified-user auth token
    (Phases.md Phase 5). JWT identity is the user's internal id."""
    user_id = get_jwt_identity()
    return db.session.get(User, int(user_id))


@dashboard_bp.get("/summary")
@jwt_required()
def summary():
    user = _current_user()
    if not user:
        return jsonify({"error": "User not found."}), 404

    since = datetime.now(timezone.utc) - timedelta(hours=24)
    events_24h = TrafficEvent.query.filter(
        TrafficEvent.user_id == user.id, TrafficEvent.created_at >= since
    ).all()

    bots = sum(1 for e in events_24h if e.label == "bot")
    suspicious = sum(1 for e in events_24h if e.label == "suspicious")
    legit = sum(1 for e in events_24h if e.label == "legit")
    visitors_today = len({(e.ip) for e in events_24h})

    # Hourly buckets for the frontend's chart (FraudChart.jsx expects a
    # `series` array — kept as a simple hourly legit/bot/suspicious count).
    buckets = {}
    for e in events_24h:
        hour_key = e.created_at.replace(minute=0, second=0, microsecond=0)
        buckets.setdefault(hour_key, {"legit": 0, "suspicious": 0, "bot": 0})
        buckets[hour_key][e.label] += 1

    series = [
        {
            "time": hour.isoformat(),
            "legit": counts["legit"],
            "suspicious": counts["suspicious"],
            "bot": counts["bot"],
        }
        for hour, counts in sorted(buckets.items())
    ]

    # FYP2 additions (new keys only; FYP1 keys unchanged).
    ml_rows = MlScore.query.filter(MlScore.user_id == user.id, MlScore.scored_at >= since).all()
    devices = (
        db.session.query(db.func.count(db.distinct(SessionBehavior.fp_hash)))
        .filter(SessionBehavior.user_id == user.id, SessionBehavior.updated_at >= since,
                SessionBehavior.fp_hash.isnot(None))
        .scalar()
    )

    return jsonify(
        {
            "mlHighRisk": sum(1 for r in ml_rows if r.tier == "high"),
            "mlMediumRisk": sum(1 for r in ml_rows if r.tier == "medium"),
            "mlScoredSessions": len(ml_rows),
            "uniqueDevicesToday": devices or 0,
            "visitorsToday": visitors_today,
            "botsCaught": bots,
            "suspiciousClicks": suspicious,
            "legitClicks": legit,
            "budgetSavedUsd": estimate_budget_saved(bots, current_app.config["ASSUMED_CPC_USD"]),
            "series": series,
        }
    ), 200


@dashboard_bp.get("/events")
@jwt_required()
def events():
    user = _current_user()
    if not user:
        return jsonify({"error": "User not found."}), 404

    # FYP2: non-numeric ?limit= used to raise a 500; now falls back to 30.
    limit = max(1, min(request.args.get("limit", 30, type=int) or 30, 100))
    rows = (
        TrafficEvent.query.filter_by(user_id=user.id)
        .order_by(TrafficEvent.created_at.desc())
        .limit(limit)
        .all()
    )
    # FYP2: attach the session's ML score (if any) to each event, additively.
    session_ids = {r.session_id for r in rows if r.session_id}
    scores = {}
    if session_ids:
        scores = {m.session_id: m.to_dict() for m in MlScore.query.filter(MlScore.session_id.in_(session_ids)).all()}
    out = []
    for r in rows:
        d = r.to_dict()
        if r.session_id in scores:
            d["ml"] = scores[r.session_id]
        out.append(d)
    return jsonify({"events": out}), 200


@dashboard_bp.get("/script")
@jwt_required()
def script_snippet():
    user = _current_user()
    if not user:
        return jsonify({"error": "User not found."}), 404

    # PUBLIC_BASE_URL (set in .env) takes priority — it's what makes every
    # customer's snippet point at your real public tunnel/domain, not just
    # whatever host their dashboard request happened to come in on.
    base_url = current_app.config["PUBLIC_BASE_URL"] or request.host_url.rstrip("/")
    snippet = (
        f'<script src="{base_url}/embed.js" data-site-id="{user.site_id}" async></script>'
    )
    return jsonify({"snippet": snippet, "siteId": user.site_id}), 200


@dashboard_bp.get("/blocklist")
@jwt_required()
def list_blocked_ips():
    user = _current_user()
    if not user:
        return jsonify({"error": "User not found."}), 404

    rows = BlockedIP.query.filter_by(user_id=user.id).order_by(BlockedIP.created_at.desc()).all()
    return jsonify({"blockedIps": [r.to_dict() for r in rows]}), 200


@dashboard_bp.post("/blocklist")
@jwt_required()
def add_blocked_ip():
    """
    Manual block (Rules.md: no existing frontend button calls this yet —
    reachable via API/Postman for now; see chat for why a frontend change
    wasn't made silently). Body: {"ip": "1.2.3.4"}.
    """
    user = _current_user()
    if not user:
        return jsonify({"error": "User not found."}), 404

    data = request.get_json(silent=True) or {}
    ip = (data.get("ip") or "").strip()

    try:
        ipaddress.ip_address(ip)
    except ValueError:
        return jsonify({"error": "Enter a valid IPv4 or IPv6 address."}), 400

    entry = block_ip(user.id, ip, reason="manual")
    db.session.commit()
    return jsonify(entry.to_dict()), 201


@dashboard_bp.delete("/blocklist/<int:block_id>")
@jwt_required()
def remove_blocked_ip(block_id):
    user = _current_user()
    if not user:
        return jsonify({"error": "User not found."}), 404

    entry = BlockedIP.query.filter_by(id=block_id, user_id=user.id).first()
    if not entry:
        return jsonify({"error": "Not found."}), 404

    db.session.delete(entry)
    db.session.commit()
    return jsonify({"ok": True}), 200
