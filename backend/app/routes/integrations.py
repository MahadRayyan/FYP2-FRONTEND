"""
FYP2 Phase 5 — ad-platform connections (OAuth per platform, Design.md §5),
the exclusion audit log, and attack-alert settings.

All endpoints need the store owner's JWT except the OAuth callbacks, which
are authenticated by a signed, time-limited `state` value instead (the
browser arrives there from Google/Meta, without our Authorization header).
"""
import json
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, redirect, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.ad_platforms import crypto, google_ads, meta
from app.ad_platforms.base import PlatformError
from app.extensions import db
from app.models import AdExclusionAttempt, AdPlatformConnection, AlertEvent, AlertSettings, User
from app.services import alerts

integrations_bp = Blueprint("integrations", __name__)

CLIENTS = {"google_ads": google_ads, "meta": meta}
STATE_MAX_AGE = 15 * 60


def _user():
    return db.session.get(User, int(get_jwt_identity()))


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="adshield-oauth-state")


def _redirect_uri(platform):
    base = current_app.config.get("PUBLIC_API_URL") or request.host_url.rstrip("/")
    return f"{base}/api/integrations/{platform}/callback"


def _mode():
    m = current_app.config.get("AD_PLATFORM_MODE", "mock")
    return m if m in ("mock", "sandbox", "live") else "mock"


def _bad(msg, code=400):
    return jsonify({"error": msg}), code


# ---- status -------------------------------------------------------------------

@integrations_bp.get("")
@jwt_required()
def status():
    user = _user()
    conns = {c.platform: c.to_dict() for c in AdPlatformConnection.query.filter_by(user_id=user.id).all()}
    return jsonify({
        "mode": _mode(),
        "platforms": {p: conns.get(p, {"platform": p, "status": "not_connected"}) for p in CLIENTS},
        "notes": {
            "google_ads": "Campaign-level IP exclusion (max 500 IPs per campaign).",
            "meta": "Meta has no IP exclusion. AdShield sends confirmed bots to Meta as a Conversions API "
                    "event and excludes the matching custom audience from your ad sets.",
        },
    }), 200


# ---- OAuth --------------------------------------------------------------------

@integrations_bp.post("/<platform>/connect")
@jwt_required()
def connect(platform):
    if platform not in CLIENTS:
        return _bad("Unknown platform.", 404)
    user = _user()
    mode = _mode()
    if mode == "mock":
        conn = _upsert(user.id, platform, mode)
        conn.account_id = conn.account_id or ("1234567890" if platform == "google_ads" else "act_000000000000")
        db.session.commit()
        return jsonify({"mock": True, "connection": conn.to_dict()}), 200
    state = _serializer().dumps({"uid": user.id, "platform": platform})
    try:
        url = CLIENTS[platform].authorization_url(state, _redirect_uri(platform))
    except PlatformError as exc:
        return _bad(str(exc), 503)
    return jsonify({"authUrl": url}), 200


@integrations_bp.get("/<platform>/callback")
def callback(platform):
    front = current_app.config["FRONTEND_ORIGIN"].rstrip("/")
    if platform not in CLIENTS:
        return redirect(f"{front}/dashboard?integration=error")
    try:
        state = _serializer().loads(request.args.get("state", ""), max_age=STATE_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return redirect(f"{front}/dashboard?integration=error&reason=state")
    if state.get("platform") != platform or request.args.get("error"):
        return redirect(f"{front}/dashboard?integration=error&reason=denied")
    try:
        tokens = CLIENTS[platform].exchange_code(request.args.get("code", ""), _redirect_uri(platform))
        conn = _upsert(int(state["uid"]), platform, _mode())
        conn.token_encrypted = crypto.encrypt(tokens["long_lived_token"])
        if tokens.get("expires_in"):
            conn.token_expires_at = google_ads.token_expiry_from_now(tokens["expires_in"])
        conn.status = "connected"
        db.session.commit()
    except Exception as exc:  # PlatformError, TokenCryptoError, network
        current_app.logger.warning("OAuth callback for %s failed: %s", platform, exc)
        db.session.rollback()
        return redirect(f"{front}/dashboard?integration=error&reason=exchange")
    return redirect(f"{front}/dashboard?integration=connected&platform={platform}")


def _upsert(user_id, platform, mode):
    conn = AdPlatformConnection.query.filter_by(user_id=user_id, platform=platform).first()
    if conn is None:
        conn = AdPlatformConnection(user_id=user_id, platform=platform, mode=mode, status="connected")
        db.session.add(conn)
    conn.mode = mode
    conn.status = "connected"
    return conn


# ---- configuration ----------------------------------------------------------

def _list_of_ids(value):
    if isinstance(value, str):
        value = value.replace("\n", ",").split(",")
    if not isinstance(value, list):
        return []
    out = []
    for v in value:
        v = "".join(ch for ch in str(v) if ch.isdigit())
        if v:
            out.append(v)
    return out[:50]


@integrations_bp.put("/<platform>/config")
@jwt_required()
def configure(platform):
    if platform not in CLIENTS:
        return _bad("Unknown platform.", 404)
    user = _user()
    conn = AdPlatformConnection.query.filter_by(user_id=user.id, platform=platform).first()
    if conn is None:
        return _bad("Connect this platform first.", 409)
    data = request.get_json(silent=True) or {}
    cfg = conn.config()
    try:
        if platform == "google_ads":
            cfg["customerId"] = google_ads._clean_customer_id(data.get("customerId") or cfg.get("customerId"))
            if data.get("loginCustomerId"):
                cfg["loginCustomerId"] = google_ads._clean_customer_id(data["loginCustomerId"])
            cfg["campaignIds"] = _list_of_ids(data.get("campaignIds", cfg.get("campaignIds", [])))
            conn.account_id = cfg["customerId"]
        else:
            cfg["adAccountId"] = meta._clean_account(data.get("adAccountId") or cfg.get("adAccountId"))
            cfg["pixelId"] = "".join(ch for ch in str(data.get("pixelId") or cfg.get("pixelId") or "") if ch.isdigit())
            cfg["adSetIds"] = _list_of_ids(data.get("adSetIds", cfg.get("adSetIds", [])))
            conn.account_id = f"act_{cfg['adAccountId']}"
            if conn.mode != "mock" and cfg["pixelId"]:
                cfg = meta.ensure_audience_and_exclusions(crypto.decrypt(conn.token_encrypted), cfg)
    except PlatformError as exc:
        return _bad(str(exc))
    except crypto.TokenCryptoError as exc:
        return _bad(str(exc), 503)
    conn.config_json = json.dumps(cfg)
    db.session.commit()
    return jsonify(conn.to_dict()), 200


@integrations_bp.get("/google_ads/campaigns")
@jwt_required()
def google_campaigns():
    user = _user()
    conn = AdPlatformConnection.query.filter_by(user_id=user.id, platform="google_ads").first()
    if conn is None:
        return _bad("Connect Google Ads first.", 409)
    if conn.mode == "mock":
        return jsonify({"campaigns": [{"id": "111111111", "name": "Demo Search campaign", "status": "ENABLED", "type": "SEARCH"},
                                      {"id": "222222222", "name": "Demo Display campaign", "status": "ENABLED", "type": "DISPLAY"}]}), 200
    try:
        return jsonify({"campaigns": google_ads.list_campaigns(crypto.decrypt(conn.token_encrypted), conn.config())}), 200
    except (PlatformError, crypto.TokenCryptoError) as exc:
        return _bad(str(exc), 502)


@integrations_bp.delete("/<platform>")
@jwt_required()
def disconnect(platform):
    user = _user()
    conn = AdPlatformConnection.query.filter_by(user_id=user.id, platform=platform).first()
    if conn is None:
        return _bad("Not connected.", 404)
    # Tokens are deleted, not just flagged. The store owner should also remove
    # AdShield's access in their Google/Meta account settings (README).
    db.session.delete(conn)
    db.session.commit()
    return jsonify({"ok": True}), 200


@integrations_bp.get("/audit")
@jwt_required()
def audit_log():
    user = _user()
    limit = max(1, min(request.args.get("limit", 50, type=int) or 50, 200))
    rows = (AdExclusionAttempt.query.filter_by(user_id=user.id)
            .order_by(AdExclusionAttempt.created_at.desc()).limit(limit).all())
    return jsonify({"attempts": [r.to_dict() for r in rows]}), 200


# ---- attack alerts ------------------------------------------------------------

def _clamp(value, lo, hi, default):
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return default


@integrations_bp.get("/alerts")
@jwt_required()
def get_alerts():
    user = _user()
    s = AlertSettings.query.filter_by(user_id=user.id).first() or AlertSettings(user_id=user.id, enabled=False,
                                                                                channel="telegram", honeypot_threshold=5,
                                                                                ml_high_threshold=20, window_minutes=10,
                                                                                cooldown_minutes=30)
    recent = (AlertEvent.query.filter_by(user_id=user.id).order_by(AlertEvent.created_at.desc()).limit(10).all())
    return jsonify({"settings": s.to_dict(), "transport": current_app.config.get("ALERT_TRANSPORT"),
                    "recent": [e.to_dict() for e in recent]}), 200


@integrations_bp.put("/alerts")
@jwt_required()
def put_alerts():
    user = _user()
    data = request.get_json(silent=True) or {}
    s = AlertSettings.query.filter_by(user_id=user.id).first()
    if s is None:
        s = AlertSettings(user_id=user.id)
        db.session.add(s)
    channel = data.get("channel", s.channel or "telegram")
    if channel not in ("telegram", "whatsapp"):
        return _bad("channel must be telegram or whatsapp.")
    s.channel = channel
    s.enabled = bool(data.get("enabled", s.enabled))
    s.weekly_report_enabled = bool(data.get("weeklyReportEnabled", s.weekly_report_enabled or False))
    if "whatsappPhone" in data and data["whatsappPhone"]:
        phone = "+" + "".join(ch for ch in str(data["whatsappPhone"]) if ch.isdigit())
        if not 8 <= len(phone) <= 16:
            return _bad("Enter the WhatsApp number in international format, e.g. +923001234567.")
        s.whatsapp_phone = phone
    if data.get("callmebotApiKey"):
        key = str(data["callmebotApiKey"]).strip()
        if not key.isalnum() or len(key) > 32:
            return _bad("The CallMeBot API key should be the short code CallMeBot sent you.")
        s.callmebot_apikey_encrypted = alerts.encrypt_secret(key)
    if "telegramChatId" in data and data["telegramChatId"] not in (None, ""):
        chat = str(data["telegramChatId"]).strip()
        if not chat.lstrip("-").isdigit() or len(chat) > 20:
            return _bad("Telegram chat id is a number (get it from @userinfobot).")
        s.telegram_chat_id = chat
    s.honeypot_threshold = _clamp(data.get("honeypotThreshold"), 1, 1000, s.honeypot_threshold or 5)
    s.ml_high_threshold = _clamp(data.get("mlHighThreshold"), 1, 10000, s.ml_high_threshold or 20)
    s.window_minutes = _clamp(data.get("windowMinutes"), 1, 1440, s.window_minutes or 10)
    s.cooldown_minutes = _clamp(data.get("cooldownMinutes"), 1, 1440, s.cooldown_minutes or 30)
    if s.enabled:
        if s.channel == "whatsapp" and not (s.whatsapp_phone and s.callmebot_apikey_encrypted):
            return _bad("WhatsApp alerts need your number and your CallMeBot API key.")
        if s.channel == "telegram" and not s.telegram_chat_id:
            return _bad("Telegram alerts need your chat id.")
    db.session.commit()
    return jsonify({"settings": s.to_dict()}), 200


@integrations_bp.post("/alerts/test")
@jwt_required()
def test_alert():
    user = _user()
    s = AlertSettings.query.filter_by(user_id=user.id).first()
    if s is None:
        return _bad("Save your alert settings first.", 409)
    event = alerts.send_alert(user, s, "test", 0, 0, datetime.now(timezone.utc))
    return jsonify(event.to_dict()), 200
