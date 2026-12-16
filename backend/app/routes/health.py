from flask import Blueprint, jsonify, current_app, request, abort

from app.services.request_utils import get_client_ip

health_bp = Blueprint("health", __name__)


@health_bp.get("/api/health")
def health_check():
    return jsonify({"status": "ok"}), 200


@health_bp.get("/api/debug/ip")
def debug_ip():
    """FYP2 Phase 6 deployment check, OFF unless DEBUG_IP_ENDPOINT=true.
    Shows how the client IP was resolved, so the proxy chain on Render can be
    confirmed (docs/SECURITY.md §2). Turn it off again afterwards."""
    if not current_app.config.get("DEBUG_IP_ENDPOINT"):
        abort(404)
    return jsonify({
        "remote_addr": request.remote_addr,
        "x_forwarded_for": request.headers.get("X-Forwarded-For"),
        "cf_connecting_ip": request.headers.get("CF-Connecting-IP"),
        "resolved_client_ip": get_client_ip(request),
    }), 200
