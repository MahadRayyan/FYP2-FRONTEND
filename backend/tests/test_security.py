"""FYP2 Phase 6 — security hardening tests (Rules.md #9: each fix is shown
failing BEFORE and passing AFTER against the actual attack)."""
import pytest
from flask import Flask, request

from app.services import request_utils as ru


def _signup(client, email="owner@store.com"):
    res = client.post("/api/auth/signup", json={"storeName": "S", "email": email,
                                                "platform": "Shopify", "password": "supersecret"})
    return res.get_json()


# --------------------------------------------------------------------------
# 1. X-Forwarded-For spoofing (Design.md §7.1)
# --------------------------------------------------------------------------

ATTACKER = "198.51.100.66"    # the attacker's real address
VICTIM = "203.0.113.10"       # innocent IP the attacker wants blocked
RENDER_PROXY = "10.21.157.68"  # Render's internal proxy (TCP peer)
CF_EDGE = "104.22.17.40"      # a Cloudflare edge address


def _resolve(fn, remote_addr, xff):
    app = Flask(__name__)
    with app.test_request_context("/", environ_base={"REMOTE_ADDR": remote_addr},
                                  headers={"X-Forwarded-For": xff} if xff else {}):
        return fn(request)


@pytest.mark.parametrize("label,remote,xff", [
    # attacker sends "X-Forwarded-For: VICTIM"; one proxy appends the real IP
    ("one proxy", RENDER_PROXY, f"{VICTIM}, {ATTACKER}"),
    # Render behind Cloudflare: Cloudflare appends attacker, Render appends edge
    ("cloudflare + render", RENDER_PROXY, f"{VICTIM}, {ATTACKER}, {CF_EDGE}"),
    # several forged entries
    ("many forged hops", RENDER_PROXY, f"1.1.1.1, {VICTIM}, 8.8.8.8, {ATTACKER}"),
])
def test_xff_spoof_before_and_after(label, remote, xff):
    before = _resolve(ru.get_client_ip_fyp1_original, remote, xff)
    after = _resolve(ru.get_client_ip, remote, xff)
    assert before != ATTACKER, f"{label}: FYP1 should have been fooled"
    assert after == ATTACKER, f"{label}: fixed resolver must return the real client"


def test_direct_connection_ignores_xff_entirely():
    # No proxy in front (e.g. local run): the header is 100% client-made.
    assert _resolve(ru.get_client_ip, ATTACKER, VICTIM) == ATTACKER
    assert _resolve(ru.get_client_ip_fyp1_original, ATTACKER, VICTIM) == VICTIM


def test_cloudflare_edge_ip_is_never_returned_as_client():
    assert _resolve(ru.get_client_ip, RENDER_PROXY, f"{ATTACKER}, {CF_EDGE}") == ATTACKER


def test_garbage_and_ipv6_in_chain():
    assert _resolve(ru.get_client_ip, RENDER_PROXY, "not-an-ip, 2001:db8::5") == "2001:db8::5"
    assert _resolve(ru.get_client_ip, RENDER_PROXY, f"{VICTIM}, garbage") == RENDER_PROXY
    assert _resolve(ru.get_client_ip, "127.0.0.1", "") == "127.0.0.1"


def test_spoofed_honeypot_hit_blocks_attacker_not_victim(client, app):
    """End-to-end version of the FYP1 evaluator's attack: forged honeypot hit
    claiming to be VICTIM. Before the fix VICTIM was auto-blocked."""
    data = _signup(client)
    site_id, token = data["user"]["siteId"], data["accessToken"]
    client.post("/api/honeypot",
                json={"site_id": site_id, "session_key": "atk-1", "field_name": "trap_link"},
                headers={"X-Forwarded-For": f"{VICTIM}, {ATTACKER}"},
                environ_base={"REMOTE_ADDR": RENDER_PROXY})
    blocked = client.get("/api/dashboard/blocklist", headers={"Authorization": f"Bearer {token}"}).get_json()
    ips = [b["ip"] for b in blocked["blockedIps"]]
    assert VICTIM not in ips
    assert ips == [ATTACKER]


# --------------------------------------------------------------------------
# 2. Rate limiting
# --------------------------------------------------------------------------

@pytest.fixture()
def limited_app():
    from app import create_app
    from app.config import TestConfig
    from app.extensions import db

    class Limited(TestConfig):
        RATELIMIT_ENABLED = True
        RATELIMIT_EVENT_PER_IP = "5 per minute"
        RATELIMIT_EVENT_PER_SITE = "8 per minute"
        RATELIMIT_HONEYPOT_PER_IP = "3 per minute"
        RATELIMIT_LOGIN_PER_IP = "100 per minute"

    app = create_app(config_class=Limited)
    from app.extensions import limiter
    limiter.reset()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


def test_event_rate_limit_per_ip(limited_app):
    client = limited_app.test_client()
    site_id = _signup(client)["user"]["siteId"]
    codes = [client.post("/api/event", json={"site_id": site_id, "session_key": f"v{i}", "type": "pageview"}).status_code
             for i in range(7)]
    assert codes[:5] == [201] * 5
    assert codes[5:] == [429, 429]


def test_rate_limit_cannot_be_dodged_with_spoofed_xff(limited_app):
    client = limited_app.test_client()
    site_id = _signup(client)["user"]["siteId"]
    codes = []
    for i in range(7):
        codes.append(client.post("/api/event", json={"site_id": site_id, "session_key": f"v{i}", "type": "pageview"},
                                 headers={"X-Forwarded-For": f"9.9.9.{i}"},
                                 environ_base={"REMOTE_ADDR": ATTACKER}).status_code)
    assert codes.count(429) == 2


def test_event_rate_limit_per_site_across_ips(limited_app):
    client = limited_app.test_client()
    site_id = _signup(client)["user"]["siteId"]
    codes = []
    for i in range(10):  # 10 different (real) IPs, 1 request each
        codes.append(client.post("/api/event", json={"site_id": site_id, "session_key": f"v{i}", "type": "pageview"},
                                 environ_base={"REMOTE_ADDR": f"198.51.100.{i + 1}"}).status_code)
    assert codes[:8] == [201] * 8 and codes[8:] == [429, 429]


def test_honeypot_rate_limit(limited_app):
    client = limited_app.test_client()
    site_id = _signup(client)["user"]["siteId"]
    codes = [client.post("/api/honeypot", json={"site_id": site_id, "session_key": f"b{i}", "field_name": "trap_link"}).status_code
             for i in range(5)]
    assert codes == [200, 200, 200, 429, 429]


# --------------------------------------------------------------------------
# 3. Signed ingestion tokens
# --------------------------------------------------------------------------

def test_token_roundtrip_and_failures(app):
    from app.services import ingest_token as it

    with app.app_context():
        tok, exp = it.issue("site123", ATTACKER, now=1_000_000)
        assert it.verify(tok, "site123", ATTACKER, now=1_000_010) == (True, "ok")
        assert it.verify(tok, "other", ATTACKER, now=1_000_010)[1] == "wrong_site"
        assert it.verify(tok, "site123", VICTIM, now=1_000_010)[1] == "ip_mismatch"
        assert it.verify(tok, "site123", ATTACKER, now=exp + 1)[1] == "expired"
        body, sig = tok.rsplit(".", 1)
        assert it.verify(body + "." + sig[:-2] + "AA", "site123", ATTACKER)[1] == "bad_signature"
        assert it.verify(None, "site123", ATTACKER)[1] == "missing"


@pytest.fixture()
def enforce_app():
    from app import create_app
    from app.config import TestConfig
    from app.extensions import db

    class Enforce(TestConfig):
        INGEST_TOKEN_MODE = "enforce"

    app = create_app(config_class=Enforce)
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


def test_enforce_mode_rejects_unsigned_event_and_accepts_signed(enforce_app):
    client = enforce_app.test_client()
    site_id = _signup(client)["user"]["siteId"]
    unsigned = client.post("/api/event", json={"site_id": site_id, "session_key": "v1", "type": "pageview"})
    assert unsigned.status_code == 401
    tok = client.post("/api/session-token", json={"site_id": site_id}).get_json()["token"]
    signed = client.post("/api/event", json={"site_id": site_id, "session_key": "v1", "type": "pageview", "t": tok})
    assert signed.status_code == 201


def test_enforce_mode_token_from_other_ip_is_rejected(enforce_app):
    client = enforce_app.test_client()
    site_id = _signup(client)["user"]["siteId"]
    tok = client.post("/api/session-token", json={"site_id": site_id},
                      environ_base={"REMOTE_ADDR": ATTACKER}).get_json()["token"]
    res = client.post("/api/event", json={"site_id": site_id, "session_key": "v1", "type": "pageview", "t": tok},
                      environ_base={"REMOTE_ADDR": VICTIM})
    assert res.status_code == 401


def test_enforce_mode_unsigned_honeypot_is_logged_not_detected(enforce_app):
    from app.models import BlockedIP, HoneypotDetection, HoneypotLog

    client = enforce_app.test_client()
    site_id = _signup(client)["user"]["siteId"]
    res = client.post("/api/honeypot", json={"site_id": site_id, "session_key": "b1", "field_name": "trap_link"})
    assert res.status_code == 200  # never tip off the caller
    with enforce_app.app_context():
        assert HoneypotLog.query.count() == 1
        assert HoneypotLog.query.first().outcome == "rejected_token"
        assert HoneypotDetection.query.count() == 0
        assert BlockedIP.query.count() == 0


def test_session_token_unknown_site(client):
    assert client.post("/api/session-token", json={"site_id": "nope"}).status_code == 404
    assert client.post("/api/session-token", json={}).status_code == 400


# --------------------------------------------------------------------------
# 4. Input validation, secrets, headers
# --------------------------------------------------------------------------

def test_overlong_session_key_rejected_not_500(client):
    site_id = _signup(client)["user"]["siteId"]
    res = client.post("/api/event", json={"site_id": site_id, "session_key": "x" * 500, "type": "pageview"})
    assert res.status_code == 400


def test_overlong_honeypot_session_key_logged_as_malformed(client, app):
    from app.models import HoneypotDetection, HoneypotLog

    site_id = _signup(client)["user"]["siteId"]
    res = client.post("/api/honeypot", json={"site_id": site_id, "session_key": "x" * 500, "field_name": "trap_link"})
    assert res.status_code == 200
    with app.app_context():
        assert HoneypotLog.query.first().outcome == "malformed"
        assert HoneypotDetection.query.count() == 0


def test_non_object_json_payload(client):
    assert client.post("/api/event", data="[1,2,3]").status_code == 400


def test_bad_limit_param_does_not_500(client):
    data = _signup(client)
    res = client.get("/api/dashboard/events?limit=abc", headers={"Authorization": f"Bearer {data['accessToken']}"})
    assert res.status_code == 200


def test_body_size_limit(client):
    res = client.post("/api/event", data="x" * (70 * 1024), content_type="text/plain")
    assert res.status_code == 413


def test_security_headers(client):
    res = client.get("/api/health")
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["Cache-Control"] == "no-store"


def test_production_refuses_placeholder_secrets():
    from app import create_app
    from app.config import Config

    class Prod(Config):
        APP_ENV = "production"
        SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
        SECRET_KEY = "change-me-in-production"
        JWT_SECRET_KEY = "dev-jwt-secret-not-for-production"

    with pytest.raises(RuntimeError, match="placeholder or short secrets"):
        create_app(config_class=Prod)


def test_production_starts_with_strong_secrets():
    from app import create_app
    from app.config import Config

    class Prod(Config):
        APP_ENV = "production"
        SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
        SECRET_KEY = "a" * 48
        JWT_SECRET_KEY = "b" * 48
        FORCE_HTTPS = True  # what APP_ENV=production sets by default

    app = create_app(config_class=Prod)
    res = app.test_client().get("/api/health", headers={"X-Forwarded-Proto": "https"})
    assert res.status_code == 200
    assert "Strict-Transport-Security" in res.headers
    redirect = app.test_client().get("/api/health", headers={"X-Forwarded-Proto": "http"})
    assert redirect.status_code == 301


def test_debug_ip_endpoint_off_by_default(client):
    assert client.get("/api/debug/ip").status_code == 404


def test_forged_jwt_with_fyp1_default_secret_is_rejected(client):
    """If production still used the FYP1 default JWT secret, this forged
    token would open any store's dashboard. With a real secret it fails."""
    import jwt as pyjwt

    _signup(client)
    forged = pyjwt.encode({"sub": "1", "type": "access", "fresh": False, "jti": "x", "nbf": 0, "iat": 0,
                           "exp": 9999999999}, "dev-jwt-secret-not-for-production", algorithm="HS256")
    # TestConfig inherits the default; show it IS forgeable there...
    res = client.get("/api/dashboard/summary", headers={"Authorization": f"Bearer {forged}"})
    assert res.status_code == 200
    # ...which is exactly why production now refuses to start with it
    # (test_production_refuses_placeholder_secrets).


# --------------------------------------------------------------------------
# 5. CORS still behaves as in FYP1 after the Flask-CORS 4 -> 6 upgrade
# --------------------------------------------------------------------------

def test_cors_public_endpoints_any_origin(client):
    for path in ("/api/event", "/api/honeypot", "/api/session-token"):
        r = client.options(path, headers={"Origin": "https://some-store.example",
                                          "Access-Control-Request-Method": "POST",
                                          "Access-Control-Request-Headers": "ngrok-skip-browser-warning"})
        assert r.headers.get("Access-Control-Allow-Origin") in ("*", "https://some-store.example"), path


def test_cors_dashboard_only_frontend_origin(client, app):
    front = app.config["FRONTEND_ORIGIN"]
    ok = client.get("/api/dashboard/summary", headers={"Origin": front})
    assert ok.headers.get("Access-Control-Allow-Origin") == front
    bad = client.get("/api/dashboard/summary", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in bad.headers
    bad2 = client.get("/api/integrations", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in bad2.headers

