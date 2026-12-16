"""
Attack-spike alerts to the store owner, at zero cost.

When does an alert fire?  check_attack_spike(user_id) runs after every
honeypot-confirmed detection and after every ML score in the "high" tier.
It counts, for that store, over the last `window_minutes`:
  * honeypot-confirmed detections  (ground truth), and
  * sessions the ML model put in the high-risk tier (an inferred signal —
    the message says so, Rules.md #3).
If either count reaches the owner's threshold and the per-store cooldown has
passed, ONE alert is sent and the cooldown restarts. So a long attack gives
one message per cooldown period, not hundreds.

How is it sent?  ALERT_TRANSPORT:
  * n8n    — POST the alert as JSON to a self-hosted n8n webhook, signed
             with HMAC-SHA256 (X-AdShield-Signature). The importable
             workflow integrations/n8n/adshield-attack-alerts.json delivers
             it to WhatsApp (CallMeBot) or Telegram. n8n Community Edition is
             free when self-hosted.
  * direct — the back end calls CallMeBot / the Telegram Bot API itself.
  * log    — record only (default; safe for tests and first deploys).

Cost: CallMeBot's WhatsApp API is free for personal use but is an
UNOFFICIAL service (not Meta's WhatsApp Business API) and has no uptime
guarantee — fine for an FYP demo, not for a commercial product. Telegram's
Bot API is official and free.
"""
import base64
import hashlib
import hmac
import json
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import requests
from cryptography.fernet import Fernet
from flask import current_app

from app.extensions import db
from app.models import AlertEvent, AlertSettings, HoneypotDetection, MlScore, User

logger = logging.getLogger("adshield.alerts")

CALLMEBOT_URL = "https://api.callmebot.com/whatsapp.php"
TELEGRAM_URL = "https://api.telegram.org/bot{token}/sendMessage"
HTTP_TIMEOUT = 15


# ---- secret storage for the CallMeBot key ----------------------------------

def _fernet():
    digest = hashlib.sha256((current_app.config["SECRET_KEY"] + "|alerts").encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value):
    return _fernet().encrypt(value.encode()).decode() if value else None


def decrypt_secret(value):
    try:
        return _fernet().decrypt(value.encode()).decode() if value else None
    except Exception:
        return None


# ---- detection ----------------------------------------------------------------

def _aware(dt):
    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


def counts_in_window(user_id, minutes, now=None):
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(minutes=minutes)
    hp = HoneypotDetection.query.filter(HoneypotDetection.user_id == user_id,
                                        HoneypotDetection.created_at >= since).count()
    ml = MlScore.query.filter(MlScore.user_id == user_id, MlScore.tier == "high",
                              MlScore.scored_at >= since).count()
    return hp, ml


def top_ips(user_id, minutes, now=None, limit=3):
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(minutes=minutes)
    rows = (db.session.query(HoneypotDetection.ip, db.func.count(HoneypotDetection.id))
            .filter(HoneypotDetection.user_id == user_id, HoneypotDetection.created_at >= since)
            .group_by(HoneypotDetection.ip).order_by(db.func.count(HoneypotDetection.id).desc())
            .limit(limit).all())
    return [{"ip": ip, "hits": n} for ip, n in rows]


def evaluate(settings, hp_count, ml_count, now=None):
    """Pure decision function. Returns kind or None."""
    now = now or datetime.now(timezone.utc)
    if not settings.enabled:
        return None
    if settings.last_alert_at is not None and \
            now - _aware(settings.last_alert_at) < timedelta(minutes=settings.cooldown_minutes):
        return None
    if hp_count >= settings.honeypot_threshold:
        return "honeypot_spike"
    if ml_count >= settings.ml_high_threshold:
        return "ml_high_risk_spike"
    return None


def build_message(store_name, kind, hp, ml, minutes, ips, dashboard_url):
    if kind == "test":
        head = f"AdShield test alert for {store_name}: alerts are working."
    elif kind == "honeypot_spike":
        head = (f"AdShield ALERT for {store_name}: {hp} bot(s) confirmed by the honeypot trap "
                f"in the last {minutes} min. Their IPs were blocked automatically.")
    else:
        head = (f"AdShield WARNING for {store_name}: {ml} session(s) rated HIGH risk by the ML model "
                f"in the last {minutes} min. This is an estimate, not a confirmation; please review.")
    lines = [head]
    if ips:
        lines.append("Top IPs: " + ", ".join(f"{i['ip']} ({i['hits']})" for i in ips))
    if dashboard_url:
        lines.append(f"Dashboard: {dashboard_url}")
    return "\n".join(lines)


# ---- delivery -----------------------------------------------------------------

def _sign(body_bytes):
    secret = current_app.config.get("N8N_WEBHOOK_SECRET")
    if not secret:
        return None
    return hmac.new(secret.encode(), body_bytes, hashlib.sha256).hexdigest()


def _deliver(settings, payload):
    transport = current_app.config.get("ALERT_TRANSPORT", "log")
    if transport == "n8n":
        url = current_app.config.get("N8N_WEBHOOK_URL")
        if not url:
            return transport, "failed", "N8N_WEBHOOK_URL not set"
        apikey = decrypt_secret(settings.callmebot_apikey_encrypted)
        body = dict(payload, recipient={
            "channel": settings.channel,
            "whatsappPhone": settings.whatsapp_phone if settings.channel == "whatsapp" else None,
            "callmebotApiKey": apikey if settings.channel == "whatsapp" else None,
            "telegramChatId": settings.telegram_chat_id if settings.channel == "telegram" else None,
        })
        raw = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()
        headers = {"Content-Type": "application/json"}
        secret = current_app.config.get("N8N_WEBHOOK_SECRET")
        if secret:
            # n8n's Webhook node checks this with "Header Auth"; the HMAC is
            # an extra integrity check for anyone who wants to verify it.
            headers["X-AdShield-Key"] = secret
            headers["X-AdShield-Signature"] = f"sha256={_sign(raw)}"
        resp = requests.post(url, data=raw, headers=headers, timeout=HTTP_TIMEOUT)
        ok = 200 <= resp.status_code < 300
        return transport, "sent" if ok else "failed", f"n8n HTTP {resp.status_code}"
    if transport == "direct":
        text = payload["message"]
        if settings.channel == "whatsapp":
            apikey = decrypt_secret(settings.callmebot_apikey_encrypted)
            if not (settings.whatsapp_phone and apikey):
                return transport, "failed", "WhatsApp phone or CallMeBot key missing"
            url = f"{CALLMEBOT_URL}?phone={quote(settings.whatsapp_phone)}&text={quote(text)}&apikey={quote(apikey)}"
            resp = requests.get(url, timeout=HTTP_TIMEOUT)
            return transport, "sent" if resp.status_code == 200 else "failed", f"CallMeBot HTTP {resp.status_code}"
        token = current_app.config.get("TELEGRAM_BOT_TOKEN")
        if not (token and settings.telegram_chat_id):
            return transport, "failed", "TELEGRAM_BOT_TOKEN or chat id missing"
        resp = requests.post(TELEGRAM_URL.format(token=token),
                             json={"chat_id": settings.telegram_chat_id, "text": text}, timeout=HTTP_TIMEOUT)
        return transport, "sent" if resp.status_code == 200 else "failed", f"Telegram HTTP {resp.status_code}"
    logger.warning("[ALERT — log transport] %s", payload["message"])
    return "log", "logged", "ALERT_TRANSPORT=log"


def send_alert(user, settings, kind, hp, ml, now=None):
    now = now or datetime.now(timezone.utc)
    ips = top_ips(user.id, settings.window_minutes, now) if kind != "test" else []
    message = build_message(user.store_name, kind, hp, ml, settings.window_minutes, ips,
                            current_app.config.get("ALERT_DASHBOARD_URL"))
    payload = {
        "event": "adshield.attack_alert", "kind": kind, "siteId": user.site_id, "store": user.store_name,
        "windowMinutes": settings.window_minutes, "honeypotDetections": hp, "mlHighRiskSessions": ml,
        "topIps": ips, "message": message, "sentAt": now.isoformat(),
        "confidence": "honeypot_confirmed" if kind == "honeypot_spike" else ("ml_inferred" if kind != "test" else "test"),
    }
    try:
        transport, status, detail = _deliver(settings, payload)
    except Exception as exc:
        transport, status, detail = current_app.config.get("ALERT_TRANSPORT", "log"), "failed", f"{type(exc).__name__}"
        logger.exception("alert delivery failed")
    event = AlertEvent(user_id=user.id, kind=kind, channel=settings.channel, transport=transport,
                       status=status, detail=detail[:255], honeypot_count=hp, ml_high_count=ml)
    db.session.add(event)
    if kind != "test":
        settings.last_alert_at = now
    db.session.commit()
    return event


def check_attack_spike(user_id, now=None):
    settings = AlertSettings.query.filter_by(user_id=user_id).first()
    if settings is None or not settings.enabled:
        return None
    hp, ml = counts_in_window(user_id, settings.window_minutes, now)
    kind = evaluate(settings, hp, ml, now)
    if kind is None:
        return None
    user = db.session.get(User, user_id)
    return send_alert(user, settings, kind, hp, ml, now)


def schedule_check(user_id):
    """Run check_attack_spike off the request path (inline in tests)."""
    from app.extensions import socketio

    app = current_app._get_current_object()

    def _job():
        with app.app_context():
            try:
                check_attack_spike(user_id)
            except Exception:
                logger.exception("attack alert check crashed")
                db.session.rollback()

    try:
        if app.config.get("AD_DISPATCH_ASYNC", True):
            socketio.start_background_task(_job)
        else:
            _job()
    except Exception:
        logger.exception("could not schedule alert check")
