from app.extensions import db
from flask import current_app

from app.models import BlockedIP, BlockedDevice


def is_ip_blocked(user_id, ip):
    return BlockedIP.query.filter_by(user_id=user_id, ip=ip).first() is not None


def block_ip(user_id, ip, reason, honeypot_detection_id=None):
    """Idempotent — blocking an already-blocked IP is a no-op, not an error."""
    existing = BlockedIP.query.filter_by(user_id=user_id, ip=ip).first()
    if existing:
        return existing

    entry = BlockedIP(user_id=user_id, ip=ip, reason=reason, honeypot_detection_id=honeypot_detection_id)
    db.session.add(entry)
    db.session.flush()
    return entry


# --- FYP2: device-fingerprint blocking (additive) ---------------------------

def is_device_blocked(user_id, fp_hash):
    if not fp_hash or not current_app.config.get("DEVICE_BLOCKING", True):
        return False
    return BlockedDevice.query.filter_by(user_id=user_id, fp_hash=fp_hash).first() is not None


def block_device(user_id, fp_hash, reason, honeypot_detection_id=None):
    if not fp_hash or not current_app.config.get("DEVICE_BLOCKING", True):
        return None
    existing = BlockedDevice.query.filter_by(user_id=user_id, fp_hash=fp_hash).first()
    if existing:
        return existing
    entry = BlockedDevice(user_id=user_id, fp_hash=fp_hash, reason=reason, honeypot_detection_id=honeypot_detection_id)
    db.session.add(entry)
    db.session.flush()
    return entry
