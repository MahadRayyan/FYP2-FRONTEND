from datetime import datetime, timezone

from flask import Blueprint, request, jsonify, current_app, Response

from app.extensions import db, socketio, limiter
from app.models import User, TrackingSession, TrafficEvent
from app.services.ua_parser import parse_user_agent
from app.services.request_utils import get_client_ip
from app.services.scoring import classify_session_event
from app.services.blocklist_service import is_ip_blocked, is_device_blocked
from app.services.behavior import fingerprint_hash
from app.services import ingest_token
from app.services.behavior import apply_summary
from app.ml.scorer import score_session
from app.services import geo
from app.services.alerts import schedule_check

tracking_bp = Blueprint("tracking", __name__)

VALID_EVENT_TYPES = {"pageview", "click"}
# FYP2: behavioural summary from the FYP2 tracker. It never creates a
# TrafficEvent row, so FYP1 dashboard counts are unchanged by it.
SUMMARY_EVENT_TYPE = "summary"

MAX_SITE_ID_LEN = 32      # users.site_id column
MAX_SESSION_KEY_LEN = 64  # sessions.session_key column


def _site_key():
    """Second rate-limit key: per site_id, so one site can't be flooded from
    many IPs either. Reads the (cached) JSON body."""
    data = request.get_json(silent=True, force=True) or {}
    site = data.get("site_id") if isinstance(data, dict) else None
    return f"site:{str(site)[:MAX_SITE_ID_LEN]}"


def _cfg(name):
    return lambda: current_app.config[name]


# Served under a neutral name: "fingerprint"/"fp" paths are common entries in
# ad-blocker filter lists (same lesson as FYP1's /tracker.js -> /embed.js).
_FPJS_WRAPPER = None


@tracking_bp.get("/e2.js")
def serve_fingerprint_lib():
    """FingerprintJS v3.4.2 (MIT, open-source edition — not the paid Pro
    API), vendored in app/static/vendor/ and wrapped so it does not leak a
    global variable into the customer's page."""
    global _FPJS_WRAPPER
    if _FPJS_WRAPPER is None:
        lib = current_app.open_resource("static/vendor/fingerprintjs-3.4.2.min.js").read().decode()
        _FPJS_WRAPPER = ("(function(){" + lib + "\n;window.__adshieldFP=FingerprintJS;})();").encode()
    resp = Response(_FPJS_WRAPPER, mimetype="application/javascript")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@tracking_bp.post("/api/session-token")
@limiter.limit(_cfg("RATELIMIT_TOKEN_PER_IP"))
def issue_session_token():
    """FYP2 Phase 6: short-lived HMAC token bound to (site_id, client IP).
    See services/ingest_token.py for what it does and does not protect."""
    data = request.get_json(silent=True, force=True) or {}
    site_id = (data.get("site_id") or "").strip() if isinstance(data, dict) else ""
    if not site_id or len(site_id) > MAX_SITE_ID_LEN:
        return jsonify({"error": "Invalid site_id."}), 400
    if ingest_token.mode() == "off":
        return jsonify({"token": None, "mode": "off"}), 200
    if not User.query.filter_by(site_id=site_id).first():
        return jsonify({"error": "Unknown site_id."}), 404
    token, exp = ingest_token.issue(site_id, get_client_ip(request))
    return jsonify({"token": token, "expiresAt": exp, "mode": ingest_token.mode()}), 200


@tracking_bp.get("/embed.js")
def serve_tracker_script():
    return Response(
        current_app.open_resource("static/tracker.js").read(),
        mimetype="application/javascript",
    )


@tracking_bp.post("/api/event")
@limiter.limit(_cfg("RATELIMIT_EVENT_PER_IP"))
@limiter.limit(_cfg("RATELIMIT_EVENT_PER_SITE"), key_func=_site_key)
def ingest_track_event():
    """
    Called from the CLIENT's store domain by embed.js — cross-origin by
    design (see CORS config in app/__init__.py). Must never 500 loudly in a
    way that could surface to the visitor; embed.js also fails silently
    on its side regardless (Rules.md #8).

    Route name deliberately avoids "track"/"analytics"/"collect" — those
    substrings, like the old /tracker.js filename, are common matches in
    ad-blocker filter lists (uBlock Origin, EasyPrivacy, Brave Shields,
    Safari ITP) and get silently blocked client-side before the request
    ever reaches this server, with no error visible anywhere.
    """
    # force=True: embed.js sends this as text/plain, not application/json
    # (kept from an earlier fix — harmless either way now, but avoids
    # relying on the declared content type at all). Body is still JSON.
    data = request.get_json(silent=True, force=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "Invalid tracking payload."}), 400
    site_id = str(data.get("site_id") or "").strip()
    session_key = str(data.get("session_key") or "").strip()
    event_type = str(data.get("type") or "").strip()
    url = str(data.get("url") or "")[:1024]

    if (not site_id or not session_key
            or event_type not in VALID_EVENT_TYPES | {SUMMARY_EVENT_TYPE}
            # FYP2 input validation: over-long values used to reach the DB
            # and fail there as a 500 (String(64) column in Postgres).
            or len(site_id) > MAX_SITE_ID_LEN or len(session_key) > MAX_SESSION_KEY_LEN):
        return jsonify({"error": "Invalid tracking payload."}), 400

    user = User.query.filter_by(site_id=site_id).first()
    if not user:
        return jsonify({"error": "Unknown site_id."}), 404

    ip = get_client_ip(request)

    # FYP2 Phase 6: signed-token check (mode off / soft / enforce).
    token_ok, token_status = ingest_token.check_request(data, site_id, ip)
    if not token_ok:
        return jsonify({"error": "Invalid or expired token."}), 401

    # A blocked IP (manually, or auto-blocked after a confirmed honeypot
    # hit — see routes/honeypot.py) stops being processed into this
    # client's fraud data going forward. Still 200 — never signal blocking
    # back to the visitor's script.
    if is_ip_blocked(user.id, ip):
        return jsonify({"ok": True, "blocked": True}), 200
    # FYP2: same treatment for a blocked device fingerprint (bot rotating IPs).
    if is_device_blocked(user.id, fingerprint_hash(user.site_id, data.get("fp"))):
        return jsonify({"ok": True, "blocked": True}), 200

    user_agent = request.headers.get("User-Agent", "")[:512]
    browser, os_name = parse_user_agent(user_agent)
    now = datetime.now(timezone.utc)

    session = TrackingSession.query.filter_by(user_id=user.id, session_key=session_key).first()

    if event_type == SUMMARY_EVENT_TYPE:
        # Behaviour summary for an existing session (sent after the
        # pageview). Unknown session -> ignored, nothing is created.
        if session is None:
            return jsonify({"ok": True, "ignored": True}), 200
        apply_summary(user, session, data.get("m"), token_status)
        session.last_seen_at = now
        score = score_session(session)
        db.session.commit()
        if score is not None:
            socketio.emit("ml_score", {"sessionId": session.id, **score.to_dict()}, room=user.site_id)
            if score.tier == "high":
                schedule_check(user.id)
        return jsonify({"ok": True}), 200

    if session is None:
        session = TrackingSession(
            user_id=user.id,
            session_key=session_key,
            ip=ip,
            user_agent=user_agent,
            browser=browser,
            os=os_name,
            started_at=now,
            last_seen_at=now,
            click_count=0,
            page_count=0,
        )
        db.session.add(session)

    session.last_seen_at = now
    session.ip = ip
    if event_type == "pageview":
        session.page_count += 1
    else:
        session.click_count += 1

    label = classify_session_event(session, event_type)

    event = TrafficEvent(
        user_id=user.id,
        session=session,
        label=label,
        type=event_type,
        url=url,
        ip=ip,
        browser=browser,
        os=os_name,
        created_at=now,
    )
    db.session.add(event)
    db.session.commit()

    # FYP2 Phase 4: additive ML risk score. Failure-safe (returns None).
    payload = event.to_dict()
    payload["geo"] = geo.lookup(ip)  # live attack map (None without GeoLite2)
    score = score_session(session)
    if score is not None:
        db.session.commit()
        payload["ml"] = score.to_dict()
        if score.tier == "high":
            schedule_check(user.id)

    socketio.emit("new_event", payload, room=user.site_id)

    return jsonify({"ok": True}), 201
