"""
Runs after a honeypot-CONFIRMED detection has been committed
(routes/honeypot.py). For every ad platform the store owner connected it
attempts an exclusion and writes one AdExclusionAttempt row — success,
failure or skip alike (Design.md §5: "always log the attempt").

Nothing else calls this: ML risk scores and FYP1 "suspicious" labels never
trigger an exclusion (Rules.md #3/#4).

Runs in a background green thread in production (an ad-platform API call
must not delay the honeypot response) and inline in tests.
"""
import logging

from flask import current_app

from app.ad_platforms import crypto, google_ads, meta
from app.ad_platforms.base import dumps
from app.extensions import db, socketio
from app.models import AdExclusionAttempt, AdPlatformConnection, HoneypotDetection

logger = logging.getLogger("adshield.adplatforms")

CLIENTS = {google_ads.PLATFORM: google_ads, meta.PLATFORM: meta}


def _run(user_id, detection_id):
    detection = db.session.get(HoneypotDetection, detection_id)
    if detection is None:
        return []
    attempts = []
    connections = AdPlatformConnection.query.filter_by(user_id=user_id, status="connected").all()
    for conn in connections:
        client = CLIENTS.get(conn.platform)
        if client is None:
            continue
        mode = conn.mode
        try:
            token = None
            if mode != "mock":
                if not conn.token_encrypted:
                    raise RuntimeError("Account connected without a token; reconnect it.")
                token = crypto.decrypt(conn.token_encrypted)
            if conn.platform == meta.PLATFORM:
                result = client.exclude_ip(detection.ip, conn, token, mode, user_agent=detection.user_agent)
            else:
                result = client.exclude_ip(detection.ip, conn, token, mode)
        except Exception as exc:
            logger.exception("Exclusion on %s failed", conn.platform)
            from app.ad_platforms.base import ExclusionResult

            result = ExclusionResult("failed", f"{type(exc).__name__}: {exc}"[:255])
        row = AdExclusionAttempt(
            user_id=user_id, platform=conn.platform, mode=mode, honeypot_detection_id=detection.id,
            ip=detection.ip, status=result.status, detail=(result.detail or "")[:255],
            request_summary=dumps(result.request_summary)[:8000],
            response_excerpt=(result.response_excerpt or "")[:2000],
        )
        db.session.add(row)
        attempts.append(row)
    db.session.commit()
    return attempts


def _run_and_notify(app, user_id, detection_id, site_id):
    with app.app_context():
        try:
            attempts = _run(user_id, detection_id)
            for a in attempts:
                socketio.emit("ad_exclusion", a.to_dict(), room=site_id)
        except Exception:
            logger.exception("ad-platform dispatch crashed")
            db.session.rollback()
        try:
            from app.services.alerts import check_attack_spike

            check_attack_spike(user_id)
        except Exception:
            logger.exception("attack alert check crashed")
            db.session.rollback()


def dispatch_confirmed_detection(user_id, detection_id):
    """Never raises into the honeypot request."""
    try:
        from app.models import User

        user = db.session.get(User, user_id)
        app = current_app._get_current_object()
        if current_app.config.get("AD_DISPATCH_ASYNC", True):
            socketio.start_background_task(_run_and_notify, app, user_id, detection_id, user.site_id)
        else:
            _run_and_notify(app, user_id, detection_id, user.site_id)
    except Exception:
        logger.exception("could not schedule ad-platform dispatch")
