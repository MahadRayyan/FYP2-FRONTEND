"""
Signed ingestion tokens — FYP2 Phase 6, Design.md §7.3 ("signed/HMAC request
tokens"). Decision record: docs/SECURITY.md §3.

Rules.md #10: site_id is PUBLIC and stays public. Nothing here tries to hide
it. What the token adds:

  * The tracker asks /api/session-token for a token when the page loads. The
    server signs (site_id, client-IP hash, expiry, nonce) with a server-only
    secret using HMAC-SHA256.
  * Every /api/event and /api/honeypot request carries the token. The server
    checks the signature, the expiry, that it was issued for this site_id
    and that the request comes from the SAME client IP it was issued to.

What that buys: a forged request now needs a token that was issued to the
attacker's own IP (the IP is resolved server-side with the fixed
get_client_ip, so it cannot be spoofed with X-Forwarded-For). An attacker
can therefore only ever produce events attributed to their own address —
they cannot make an innocent IP look like a bot — and every token expires.
Token issuance is rate-limited per IP.

What it does NOT do (Rules.md #4): a determined attacker can still run a
script that requests tokens and sends fake events from IPs they control.
An endpoint any visitor's browser must be able to call can never be as
strongly protected as an authenticated one (Design.md §7.4).
"""

import base64
import hashlib
import hmac
import secrets
import time

from flask import current_app

TOKEN_VERSION = "v1"


def _secret():
    configured = current_app.config.get("INGEST_TOKEN_SECRET")
    if configured:
        return configured.encode()
    # Derive a separate key from SECRET_KEY so the two are never identical.
    return hmac.new(current_app.config["SECRET_KEY"].encode(), b"adshield-ingest-token", hashlib.sha256).digest()


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text):
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _ip_hash(ip):
    # The token is visible in the browser; don't put the raw IP in it.
    return hmac.new(_secret(), f"ip:{ip}".encode(), hashlib.sha256).hexdigest()[:16]


def _sign(payload):
    return _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest())


def issue(site_id, ip, now=None):
    now = int(now if now is not None else time.time())
    exp = now + int(current_app.config["INGEST_TOKEN_TTL_SECONDS"])
    payload = f"{TOKEN_VERSION}|{site_id}|{_ip_hash(ip)}|{exp}|{secrets.token_hex(6)}"
    return f"{_b64(payload.encode())}.{_sign(payload)}", exp


def verify(token, site_id, ip, now=None):
    """Returns (ok: bool, reason: str). reason is one of: ok, missing,
    malformed, bad_signature, wrong_site, expired, ip_mismatch."""
    if not token or not isinstance(token, str):
        return False, "missing"
    if len(token) > 512 or "." not in token:
        return False, "malformed"
    body, sig = token.rsplit(".", 1)
    try:
        payload = _unb64(body).decode()
    except Exception:
        return False, "malformed"
    if not hmac.compare_digest(_sign(payload), sig):
        return False, "bad_signature"
    parts = payload.split("|")
    if len(parts) != 5 or parts[0] != TOKEN_VERSION:
        return False, "malformed"
    _, token_site, token_ip, exp, _nonce = parts
    if not hmac.compare_digest(token_site, site_id or ""):
        return False, "wrong_site"
    now = int(now if now is not None else time.time())
    try:
        if now > int(exp):
            return False, "expired"
    except ValueError:
        return False, "malformed"
    if not hmac.compare_digest(token_ip, _ip_hash(ip)):
        return False, "ip_mismatch"
    return True, "ok"


def mode():
    m = current_app.config.get("INGEST_TOKEN_MODE", "soft")
    return m if m in ("off", "soft", "enforce") else "soft"


def check_request(payload, site_id, ip):
    """Applies the configured mode. Returns (allowed: bool, status: str)."""
    m = mode()
    if m == "off":
        return True, "not_checked"
    ok, reason = verify((payload or {}).get("t"), site_id, ip)
    if ok:
        return True, "valid"
    if m == "soft":
        current_app.logger.info("ingest token %s for site %s (soft mode, accepted)", reason, site_id)
        return True, f"invalid_{reason}"
    return False, f"invalid_{reason}"
