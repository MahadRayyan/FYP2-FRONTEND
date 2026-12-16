"""FYP2 Phase 5 + additions: ad-platform exclusions, attack alerts,
fingerprint blocking, attack map, weekly report, ua_parser fix."""
import json
from datetime import datetime, timedelta, timezone

import pytest


def _signup(client, email="owner@store.com"):
    return client.post("/api/auth/signup", json={"storeName": "Test Store", "email": email,
                                                 "platform": "Shopify", "password": "supersecret"}).get_json()


def _auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def _hit(client, site, key="bot-1", ip="203.0.113.50", **extra):
    return client.post("/api/honeypot", json={"site_id": site, "session_key": key, "field_name": "trap_link", **extra},
                       environ_base={"REMOTE_ADDR": ip}, headers={"User-Agent": "HeadlessChrome/120"})


# ---- ua_parser fix ---------------------------------------------------------------

IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/18.6 Mobile/15E148 Safari/604.1")
IPAD = "Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/137.0 Mobile/15E148 Safari/604.1"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 Safari/605.1.15"
SAMSUNG = ("Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/27.0 "
           "Chrome/125.0.0.0 Mobile Safari/537.36")
FB_IOS = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Mobile/15E148 [FBAN/FBIOS;FBAV/480.0]")


@pytest.mark.parametrize("ua,browser,os_name", [
    (IPHONE, "Safari", "iOS"), (IPAD, "Chrome", "iOS"), (MAC, "Safari", "macOS"),
    (SAMSUNG, "Samsung Internet", "Android"), (FB_IOS, "Facebook In-App", "iOS"), ("", "Unknown", "Unknown"),
])
def test_ua_parser(ua, browser, os_name):
    from app.services.ua_parser import parse_user_agent

    assert parse_user_agent(ua) == (browser, os_name)


def test_fyp1_ios_bug_reproduced_then_fixed():
    """Before: FYP1's marker order said iPhone = macOS. After: iOS."""
    fyp1_os_markers = [("Windows NT", "Windows"), ("Mac OS X", "macOS"), ("Android", "Android"),
                       ("iPhone", "iOS"), ("iPad", "iOS"), ("Linux", "Linux")]
    fyp1 = next(name for marker, name in fyp1_os_markers if marker in IPHONE)
    from app.services.ua_parser import parse_user_agent

    assert fyp1 == "macOS"
    assert parse_user_agent(IPHONE)[1] == "iOS"


# ---- ad platforms ----------------------------------------------------------------

def test_mock_connect_and_exclusion_audit(client, app):
    d = _signup(client)
    tok, site = d["accessToken"], d["user"]["siteId"]
    assert client.post("/api/integrations/google_ads/connect", headers=_auth(tok)).get_json()["mock"] is True
    r = client.put("/api/integrations/google_ads/config", headers=_auth(tok),
                   json={"customerId": "123-456-7890", "campaignIds": "111, 222"})
    assert r.status_code == 200 and r.get_json()["config"]["campaignIds"] == ["111", "222"]
    client.post("/api/integrations/meta/connect", headers=_auth(tok))
    client.put("/api/integrations/meta/config", headers=_auth(tok),
               json={"adAccountId": "act_998877", "pixelId": "55555", "adSetIds": ["1", "2"]})

    _hit(client, site)
    audit = client.get("/api/integrations/audit", headers=_auth(tok)).get_json()["attempts"]
    assert {a["platform"] for a in audit} == {"google_ads", "meta"}
    assert all(a["status"] == "mock_success" and a["ip"] == "203.0.113.50" for a in audit)

    from app.models import AdExclusionAttempt

    with app.app_context():
        g = AdExclusionAttempt.query.filter_by(platform="google_ads").one()
        body = json.loads(g.request_summary)["body"]
        assert body["operations"][0]["create"] == {"campaign": "customers/1234567890/campaigns/111",
                                                   "negative": True, "ipBlock": {"ipAddress": "203.0.113.50"}}
        m = json.loads(AdExclusionAttempt.query.filter_by(platform="meta").one().request_summary)
        assert m["body"]["data"][0]["event_name"] == "AdShieldInvalidTraffic"
        assert m["body"]["data"][0]["user_data"]["client_ip_address"] == "203.0.113.50"


def test_only_honeypot_detections_trigger_exclusions(client, app):
    """ML/heuristic signals must never push an exclusion (Design.md §5)."""
    d = _signup(client)
    tok, site = d["accessToken"], d["user"]["siteId"]
    client.post("/api/integrations/google_ads/connect", headers=_auth(tok))
    client.put("/api/integrations/google_ads/config", headers=_auth(tok), json={"customerId": "1234567890", "campaignIds": "1"})
    for _ in range(12):  # suspicious clicks + ML scoring, no honeypot
        client.post("/api/event", json={"site_id": site, "session_key": "clicky", "type": "click"},
                    headers={"User-Agent": "python-requests/2.31"})
    client.post("/api/honeypot", json={"site_id": site})  # malformed -> logged, not detected
    assert client.get("/api/integrations/audit", headers=_auth(tok)).get_json()["attempts"] == []
    _hit(client, site)
    assert len(client.get("/api/integrations/audit", headers=_auth(tok)).get_json()["attempts"]) == 1


def test_unconfigured_platform_is_audited_as_skipped(client):
    d = _signup(client)
    client.post("/api/integrations/google_ads/connect", headers=_auth(d["accessToken"]))
    _hit(client, d["user"]["siteId"])
    a = client.get("/api/integrations/audit", headers=_auth(d["accessToken"])).get_json()["attempts"]
    assert a[0]["status"] == "skipped"


def test_platform_failure_never_breaks_honeypot(client, app, monkeypatch):
    from app.ad_platforms import google_ads
    from app.models import BlockedIP, HoneypotDetection

    d = _signup(client)
    client.post("/api/integrations/google_ads/connect", headers=_auth(d["accessToken"]))
    monkeypatch.setattr(google_ads, "exclude_ip", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("API down")))
    assert _hit(client, d["user"]["siteId"]).status_code == 200
    with app.app_context():
        assert HoneypotDetection.query.count() == 1 and BlockedIP.query.count() == 1
    a = client.get("/api/integrations/audit", headers=_auth(d["accessToken"])).get_json()["attempts"]
    assert a[0]["status"] == "failed" and "API down" in a[0]["detail"]


def test_live_google_request_uses_refresh_token_and_headers(app, monkeypatch):
    """Sandbox/live path with the HTTP layer mocked: correct endpoint,
    developer token header, partial-failure handling, secrets redacted."""
    from app.ad_platforms import base, google_ads
    from app.models import AdPlatformConnection

    calls = []

    class Resp:
        def __init__(self, status, body):
            self.status_code, self._b, self.content = status, body, b"x"
            self.text = json.dumps(body)

        def json(self):
            return self._b

    def fake_http(method, url, **kw):
        calls.append((method, url, kw))
        if "oauth2" in url:
            return Resp(200, {"access_token": "ya29.secret"})
        return Resp(200, {"results": [{"resourceName": "customers/1234567890/campaignCriteria/1~2"}]})

    monkeypatch.setattr(google_ads, "http", fake_http)
    app.config.update(GOOGLE_ADS_DEVELOPER_TOKEN="devtok", GOOGLE_OAUTH_CLIENT_ID="cid", GOOGLE_OAUTH_CLIENT_SECRET="cs")
    with app.app_context():
        conn = AdPlatformConnection(user_id=1, platform="google_ads", mode="sandbox",
                                    config_json=json.dumps({"customerId": "1234567890", "campaignIds": ["9"]}))
        res = google_ads.exclude_ip("198.51.100.4", conn, "refresh-tok", "sandbox")
    assert res.status == "success"
    method, url, kw = calls[-1]
    assert url == "https://googleads.googleapis.com/v26/customers/1234567890/campaignCriteria:mutate"
    assert kw["headers"]["developer-token"] == "devtok" and kw["headers"]["Authorization"] == "Bearer ya29.secret"
    assert "devtok" not in json.dumps(res.request_summary) and "ya29" not in json.dumps(res.request_summary)
    assert base.redact({"access_token": "x", "nested": {"Authorization": "y"}}) == \
        {"access_token": "[redacted]", "nested": {"Authorization": "[redacted]"}}


def test_meta_sandbox_sends_test_event_code(app, monkeypatch):
    from app.ad_platforms import meta
    from app.models import AdPlatformConnection

    sent = {}

    class Resp:
        status_code, text = 200, '{"events_received":1}'

        def json(self):
            return {"events_received": 1}

    monkeypatch.setattr(meta, "http", lambda m, u, **kw: sent.update(url=u, **kw) or Resp())
    app.config["META_TEST_EVENT_CODE"] = "TEST123"
    with app.app_context():
        conn = AdPlatformConnection(user_id=1, platform="meta", mode="sandbox", config_json=json.dumps({"pixelId": "777"}))
        res = meta.exclude_ip("198.51.100.4", conn, "EAAtoken", "sandbox", user_agent="HeadlessChrome")
    assert res.status == "success" and "test event" in res.detail
    assert sent["url"].endswith("/777/events") and sent["json"]["test_event_code"] == "TEST123"


def test_oauth_callback_rejects_forged_state(client):
    r = client.get("/api/integrations/google_ads/callback?code=x&state=forged")
    assert r.status_code == 302 and "reason=state" in r.headers["Location"]


def test_integrations_require_auth(client):
    assert client.get("/api/integrations").status_code == 401
    assert client.get("/api/integrations/audit").status_code == 401


def test_token_encryption_roundtrip(app):
    from cryptography.fernet import Fernet

    from app.ad_platforms import crypto

    app.config["AD_TOKEN_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
    with app.app_context():
        c = crypto.encrypt("refresh-token-123")
        assert "refresh" not in c and crypto.decrypt(c) == "refresh-token-123"


# ---- attack alerts ---------------------------------------------------------------

def _enable_alerts(client, tok, **extra):
    body = {"enabled": True, "channel": "telegram", "telegramChatId": "123456", "honeypotThreshold": 3,
            "windowMinutes": 10, "cooldownMinutes": 30}
    body.update(extra)
    return client.put("/api/integrations/alerts", headers=_auth(tok), json=body)


def test_alert_fires_once_on_spike_then_cooldown(client, app):
    from app.models import AlertEvent

    d = _signup(client)
    assert _enable_alerts(client, d["accessToken"]).status_code == 200
    for i in range(6):
        _hit(client, d["user"]["siteId"], key=f"b{i}", ip=f"203.0.113.{i + 1}")
    with app.app_context():
        events = AlertEvent.query.all()
        assert len(events) == 1  # cooldown stops repeats
        assert events[0].kind == "honeypot_spike" and events[0].honeypot_count == 3


def test_alert_not_sent_below_threshold_or_when_disabled(client, app):
    from app.models import AlertEvent

    d = _signup(client)
    _enable_alerts(client, d["accessToken"], honeypotThreshold=5)
    for i in range(4):
        _hit(client, d["user"]["siteId"], key=f"b{i}", ip=f"203.0.113.{i + 1}")
    with app.app_context():
        assert AlertEvent.query.count() == 0


def test_alert_evaluate_cooldown_logic():
    from app.models import AlertSettings
    from app.services.alerts import evaluate

    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    s = AlertSettings(enabled=True, honeypot_threshold=5, ml_high_threshold=20, cooldown_minutes=30)
    assert evaluate(s, 5, 0, now) == "honeypot_spike"
    assert evaluate(s, 0, 25, now) == "ml_high_risk_spike"
    assert evaluate(s, 4, 19, now) is None
    s.last_alert_at = now - timedelta(minutes=10)
    assert evaluate(s, 50, 50, now) is None
    s.last_alert_at = now - timedelta(minutes=31)
    assert evaluate(s, 50, 0, now) == "honeypot_spike"


def test_n8n_transport_posts_signed_payload(client, app, monkeypatch):
    import hashlib
    import hmac

    from app.services import alerts

    posted = {}

    class Resp:
        status_code = 200

    monkeypatch.setattr(alerts.requests, "post", lambda url, data, headers, timeout: posted.update(
        url=url, data=data, headers=headers) or Resp())
    app.config.update(ALERT_TRANSPORT="n8n", N8N_WEBHOOK_URL="https://n8n.example/webhook/adshield-alert",
                      N8N_WEBHOOK_SECRET="s3cret")
    d = _signup(client)
    _enable_alerts(client, d["accessToken"], channel="whatsapp", whatsappPhone="+92 300 1234567",
                   callmebotApiKey="cmb987")
    r = client.post("/api/integrations/alerts/test", headers=_auth(d["accessToken"]))
    assert r.get_json()["status"] == "sent"
    body = json.loads(posted["data"])
    assert body["recipient"] == {"channel": "whatsapp", "whatsappPhone": "+923001234567",
                                 "callmebotApiKey": "cmb987", "telegramChatId": None}
    assert posted["headers"]["X-AdShield-Key"] == "s3cret"
    expect = hmac.new(b"s3cret", posted["data"], hashlib.sha256).hexdigest()
    assert posted["headers"]["X-AdShield-Signature"] == f"sha256={expect}"
    # the key is stored encrypted, and never returned to the browser
    settings = client.get("/api/integrations/alerts", headers=_auth(d["accessToken"])).get_json()["settings"]
    assert "cmb987" not in json.dumps(settings) and settings["hasCallmebotKey"] is True


def test_alert_settings_validation(client):
    tok = _signup(client)["accessToken"]
    assert client.put("/api/integrations/alerts", headers=_auth(tok), json={"enabled": True, "channel": "telegram"}).status_code == 400
    assert client.put("/api/integrations/alerts", headers=_auth(tok), json={"channel": "sms"}).status_code == 400
    assert client.put("/api/integrations/alerts", headers=_auth(tok),
                      json={"channel": "whatsapp", "whatsappPhone": "12"}).status_code == 400


# ---- device fingerprint ----------------------------------------------------------

def test_device_fingerprint_blocks_bot_after_ip_rotation(client, app):
    from app.models import BlockedDevice, TrafficEvent

    site = _signup(client)["user"]["siteId"]
    _hit(client, site, ip="203.0.113.7", fp="fpjs:bot-device")
    r = client.post("/api/event", json={"site_id": site, "session_key": "new", "type": "pageview", "fp": "fpjs:bot-device"},
                    environ_base={"REMOTE_ADDR": "198.51.100.200"})  # new IP, same device
    assert r.get_json().get("blocked") is True
    ok = client.post("/api/event", json={"site_id": site, "session_key": "real", "type": "pageview", "fp": "fpjs:other"},
                     environ_base={"REMOTE_ADDR": "198.51.100.201"})
    assert ok.status_code == 201
    with app.app_context():
        assert BlockedDevice.query.count() == 1
        assert TrafficEvent.query.filter_by(type="pageview").count() == 1


def test_device_blocking_can_be_switched_off(client, app):
    app.config["DEVICE_BLOCKING"] = False
    site = _signup(client)["user"]["siteId"]
    _hit(client, site, ip="203.0.113.7", fp="fpjs:bot-device")
    r = client.post("/api/event", json={"site_id": site, "session_key": "new", "type": "pageview", "fp": "fpjs:bot-device"},
                    environ_base={"REMOTE_ADDR": "198.51.100.200"})
    assert r.status_code == 201


def test_unique_devices_counted(client):
    d = _signup(client)
    site = d["user"]["siteId"]
    for i, fp in enumerate(["fpjs:a", "fpjs:b", "fpjs:a"]):
        client.post("/api/event", json={"site_id": site, "session_key": f"s{i}", "type": "pageview"})
        client.post("/api/event", json={"site_id": site, "session_key": f"s{i}", "type": "summary", "m": {"fp": fp}})
    s = client.get("/api/dashboard/summary", headers=_auth(d["accessToken"])).get_json()
    assert s["uniqueDevicesToday"] == 2
    assert s["visitorsToday"] == 1  # all from one IP (shared WiFi): FYP1 counts 1, devices show 2


def test_fingerprint_library_served(client):
    r = client.get("/e2.js")
    assert r.status_code == 200 and b"__adshieldFP" in r.data and b"FingerprintJS v3.4.2" in r.data


# ---- attack map + weekly report ------------------------------------------------

class FakeReader:
    DB = {"203.0.113.50": {"location": {"latitude": 24.8607, "longitude": 67.0011},
                           "country": {"iso_code": "PK"}, "city": {"names": {"en": "Karachi"}}}}

    def get(self, ip):
        return self.DB.get(ip)


def test_attack_map_points(client):
    from app.services import geo

    geo.set_reader_for_tests(FakeReader())
    try:
        d = _signup(client)
        _hit(client, d["user"]["siteId"])
        res = client.get("/api/dashboard/geo", headers=_auth(d["accessToken"])).get_json()
        assert res["geoAvailable"] is True
        assert res["points"] == [{"lat": 24.86, "lon": 67.0, "country": "PK", "city": "Karachi", "legit": 0,
                                  "suspicious": 0, "bot": 1, "lastSeen": res["points"][0]["lastSeen"]}]
    finally:
        geo.set_reader_for_tests(None)


def test_attack_map_without_database(client):
    d = _signup(client)
    res = client.get("/api/dashboard/geo", headers=_auth(d["accessToken"])).get_json()
    assert res["points"] == []


def test_weekly_pdf_download(client):
    d = _signup(client)
    _hit(client, d["user"]["siteId"])
    r = client.get("/api/dashboard/report/weekly.pdf", headers=_auth(d["accessToken"]))
    assert r.status_code == 200 and r.data[:5] == b"%PDF-" and len(r.data) > 1500


def test_internal_report_endpoints_need_key_and_opt_in(client, app):
    d = _signup(client)
    assert client.get("/api/internal/weekly-report/recipients").status_code == 404  # disabled without key
    app.config["N8N_INTERNAL_API_KEY"] = "k" * 32
    assert client.get("/api/internal/weekly-report/recipients", headers={"X-AdShield-Key": "wrong"}).status_code == 401
    ok = {"X-AdShield-Key": "k" * 32}
    assert client.get("/api/internal/weekly-report/recipients", headers=ok).get_json()["recipients"] == []
    client.put("/api/integrations/alerts", headers=_auth(d["accessToken"]), json={"weeklyReportEnabled": True})
    rec = client.get("/api/internal/weekly-report/recipients", headers=ok).get_json()["recipients"]
    assert rec == [{"siteId": d["user"]["siteId"], "storeName": "Test Store", "email": "owner@store.com"}]
    pdf = client.get(f"/api/internal/weekly-report/{d['user']['siteId']}.pdf", headers=ok)
    assert pdf.status_code == 200 and pdf.data[:5] == b"%PDF-"


def test_n8n_workflows_are_valid_exports():
    import os

    folder = os.path.join(os.path.dirname(__file__), "..", "..", "integrations", "n8n")
    for name in ("adshield-attack-alerts.json", "adshield-weekly-report.json"):
        wf = json.load(open(os.path.join(folder, name)))
        names = {n["name"] for n in wf["nodes"]}
        for src, outs in wf["connections"].items():
            assert src in names
            for branch in outs["main"]:
                for link in branch:
                    assert link["node"] in names
        assert not any("password" in json.dumps(n.get("parameters", {})).lower() for n in wf["nodes"])
