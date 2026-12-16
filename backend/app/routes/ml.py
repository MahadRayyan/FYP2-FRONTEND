"""FYP2 Phase 4 — ML dashboard endpoints (JWT, read-only)."""
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.ml.scorer import model_info
from app.models import MlScore, TrackingSession, User

ml_bp = Blueprint("ml", __name__)


def _user():
    return db.session.get(User, int(get_jwt_identity()))


@ml_bp.get("/model")
@jwt_required()
def model():
    info = model_info()
    if info is None:
        return jsonify({"available": False}), 200
    return jsonify({"available": True, **info}), 200


@ml_bp.get("/sessions")
@jwt_required()
def risky_sessions():
    """Highest-risk sessions of the last 24 h (default tier=high)."""
    user = _user()
    if not user:
        return jsonify({"error": "User not found."}), 404
    tier = request.args.get("tier", "high")
    limit = max(1, min(request.args.get("limit", 20, type=int) or 20, 100))
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    q = (db.session.query(MlScore, TrackingSession)
         .join(TrackingSession, TrackingSession.id == MlScore.session_id)
         .filter(MlScore.user_id == user.id, MlScore.scored_at >= since))
    if tier in ("high", "medium", "low"):
        q = q.filter(MlScore.tier == tier)
    rows = q.order_by(MlScore.risk_score.desc()).limit(limit).all()
    return jsonify({"sessions": [{
        "sessionId": s.id, "ip": s.ip, "browser": s.browser, "os": s.os,
        "pages": s.page_count, "clicks": s.click_count, **m.to_dict()} for m, s in rows]}), 200
