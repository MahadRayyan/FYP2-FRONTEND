from app.services import honeypot_validation as hv


# --- pure unit tests for named validation functions ---

def test_is_well_formed_accepts_valid_payload():
    ok, reason = hv.is_well_formed({"site_id": "abc", "session_key": "s1", "field_name": "trap_link"})
    assert ok is True
    assert reason is None


def test_is_well_formed_rejects_missing_field():
    ok, reason = hv.is_well_formed({"site_id": "abc", "session_key": "s1"})
    assert ok is False
    assert "field_name" in reason


def test_is_duplicate_hit_true_within_window():
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    last = now
    assert hv.is_duplicate_hit(last, debounce_seconds=30, now=now) is True


def test_is_duplicate_hit_false_after_window():
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    last = now - timedelta(seconds=60)
    assert hv.is_duplicate_hit(last, debounce_seconds=30, now=now) is False


def test_decide_outcome_malformed():
    outcome, reason = hv.decide_outcome({}, None, debounce_seconds=30)
    assert outcome == "malformed"


def test_decide_outcome_detected():
    payload = {"site_id": "abc", "session_key": "s1", "field_name": "trap_link"}
    outcome, reason = hv.decide_outcome(payload, None, debounce_seconds=30)
    assert outcome == "detected"


# --- end-to-end endpoint tests ---

def _signup_and_verify(client, email="owner@store.com"):
    signup_res = client.post(
        "/api/auth/signup",
        json={"storeName": "Test Store", "email": email, "platform": "Shopify", "password": "supersecret"},
    )
    return signup_res.get_json()["user"]["siteId"]


def test_honeypot_hit_promotes_to_detected(client, app):
    site_id = _signup_and_verify(client)

    res = client.post(
        "/api/honeypot",
        json={"site_id": site_id, "session_key": "bot-session-1", "field_name": "trap_link"},
    )
    assert res.status_code == 200

    from app.models import HoneypotLog, HoneypotDetection

    with app.app_context():
        logs = HoneypotLog.query.all()
        detections = HoneypotDetection.query.all()
        assert len(logs) == 1
        assert logs[0].outcome == "detected"
        assert len(detections) == 1
        assert detections[0].log_id == logs[0].id


def test_malformed_honeypot_request_logged_not_detected(client, app):
    site_id = _signup_and_verify(client)

    res = client.post("/api/honeypot", json={"site_id": site_id})  # missing session_key/field_name
    assert res.status_code == 200

    from app.models import HoneypotLog, HoneypotDetection

    with app.app_context():
        assert HoneypotLog.query.count() == 1
        assert HoneypotLog.query.first().outcome == "malformed"
        assert HoneypotDetection.query.count() == 0


def test_duplicate_within_debounce_logged_not_detected(client, app):
    site_id = _signup_and_verify(client)
    payload = {"site_id": site_id, "session_key": "bot-session-2", "field_name": "trap_link"}

    first = client.post("/api/honeypot", json=payload)
    second = client.post("/api/honeypot", json=payload)
    assert first.status_code == 200
    assert second.status_code == 200

    from app.models import HoneypotLog, HoneypotDetection

    with app.app_context():
        assert HoneypotLog.query.count() == 2
        assert HoneypotDetection.query.count() == 1
        outcomes = sorted(l.outcome for l in HoneypotLog.query.all())
        assert outcomes == ["detected", "duplicate_debounced"]
