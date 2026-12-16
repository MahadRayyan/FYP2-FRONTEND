import json
from datetime import datetime, timezone

from flask import Blueprint, request, jsonify, current_app

from app.extensions import db, socketio, limiter
from app.models import User, HoneypotLog, HoneypotDetection, TrafficEvent
from app.services import honeypot_validation as hv
from app.services.request_utils import get_client_ip
from app.services.ua_parser import parse_user_agent
from app.services.blocklist_service import block_ip, block_device
from app.services.behavior import fingerprint_hash
from app.services import ingest_token
from app.ad_platforms.dispatcher import dispatch_confirmed_detection

honeypot_bp = Blueprint("honeypot", __name__)


def _site_key():
    data = request.get_json(silent=True, force=True) or {}
    site = data.get("site_id") if isinstance(data, dict) else None
    return f"hp-site:{str(site)[:32]}"


@honeypot_bp.post("/api/honeypot")
@limiter.limit(lambda: current_app.config["RATELIMIT_HONEYPOT_PER_IP"])
@limiter.limit(lambda: current_app.config["RATELIMIT_HONEYPOT_PER_SITE"], key_func=_site_key)
def ingest_honeypot_hit():
    """
    EVERY request here is logged, no matter the outcome (Rules.md #5).
    Only requests that pass hv.decide_outcome() get promoted to
    HoneypotDetection, and every detection carries a foreign key back to
    its originating log row.
    """
    # force=True — see comment in routes/tracking.py for why.
    payload = request.get_json(silent=True, force=True) or {}
    ip = get_client_ip(request)
    user_agent = request.headers.get("User-Agent", "")[:512]
    now = datetime.now(timezone.utc)

    site_id = payload.get("site_id") if isinstance(payload, dict) else None
    site_id = site_id if isinstance(site_id, str) and len(site_id) <= 32 else None
    user = User.query.filter_by(site_id=site_id).first() if site_id else None

    if user is None:
        # Still log it (we just can't attribute it to a client) — but there's
        # no user_id to hang it on since that FK is required, so we reject
        # at the edge. This is the one case logged only via server logs,
        # not the DB, since honeypot_logs.user_id is NOT NULL by design.
        current_app.logger.info("Honeypot hit with unknown/missing site_id from %s", ip)
        return jsonify({"error": "Unknown site_id."}), 404

    session_key = payload.get("session_key") if isinstance(payload, dict) else None
    if not isinstance(session_key, str):
        session_key = None
    elif len(session_key) > 64:
        # FYP2: an over-long key used to reach the String(64) column and fail
        # as a 500; now the hit is still LOGGED, but as malformed.
        payload = dict(payload, session_key="")
        session_key = session_key[:64]

    last_detection = None
    if session_key:
        last_log = (
            HoneypotLog.query.filter_by(user_id=user.id, session_key=session_key, outcome="detected")
            .order_by(HoneypotLog.created_at.desc())
            .first()
        )
        if last_log:
            last_detection = last_log.created_at

    outcome, reason = hv.decide_outcome(
        payload, last_detection, current_app.config["HONEYPOT_DEBOUNCE_SECONDS"], now=now
    )

    # FYP2 Phase 6: signed-token check. In "enforce" mode a hit without a
    # valid token is still LOGGED (audit trail, Rules.md #5 of FYP1) but is
    # never promoted to DETECTED, so it can't auto-block anyone.
    if outcome == "detected":
        token_ok, token_status = ingest_token.check_request(payload, site_id, ip)
        if not token_ok:
            outcome, reason = "rejected_token", token_status

    log = HoneypotLog(
        user_id=user.id,
        session_key=session_key,
        ip=ip,
        user_agent=user_agent,
        raw_payload=json.dumps(payload)[:4000],
        outcome=outcome,
        rejection_reason=reason,
        created_at=now,
    )
    db.session.add(log)
    db.session.flush()  # assigns log.id without committing yet

    if outcome != "detected":
        db.session.commit()
        # Always 200 — this endpoint should never tip off a bot that it was
        # rejected vs. logged; the distinction is purely internal.
        return jsonify({"ok": True}), 200

    detection = HoneypotDetection(user_id=user.id, log_id=log.id, ip=ip, user_agent=user_agent, created_at=now)
    db.session.add(detection)
    db.session.flush()

    # Auto-block: a honeypot hit is, by design, a 100%-confidence bot
    # signal (per the proposal — no human can see or click an
    # off-screen trap link), so automatically blocking here doesn't carry
    # the false-positive risk that auto-blocking based on behavioral
    # heuristics ("suspicious") would. "Suspicious"-labeled traffic is
    # never auto-blocked — only ever a manual decision via the blocklist
    # endpoint in routes/dashboard.py.
    block_ip(user.id, ip, reason="auto_honeypot", honeypot_detection_id=detection.id)
    # FYP2: also block the bot's device fingerprint, if the tracker sent one.
    block_device(user.id, fingerprint_hash(user.site_id, payload.get("fp")), "auto_honeypot", detection.id)

    browser, os_name = parse_user_agent(user_agent)
    event = TrafficEvent(
        user_id=user.id,
        honeypot_detection_id=detection.id,
        label="bot",
        type="honeypot",
        url=payload.get("url"),
        ip=ip,
        browser=browser,
        os=os_name,
        created_at=now,
    )
    db.session.add(event)
    db.session.commit()

    from app.services import geo

    socketio.emit("new_event", {**event.to_dict(), "geo": geo.lookup(ip)}, room=user.site_id)

    # FYP2 Phase 5: push the confirmed IP to any ad platform this store owner
    # connected. Only honeypot-CONFIRMED detections reach this line (never
    # ML-only or heuristic signals — Design.md §5). Failure-safe.
    dispatch_confirmed_detection(user.id, detection.id)

    return jsonify({"ok": True}), 200
