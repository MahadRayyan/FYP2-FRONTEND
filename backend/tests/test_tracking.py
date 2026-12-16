def _signup_and_verify(client, email="owner@store.com"):
    signup_res = client.post(
        "/api/auth/signup",
        json={"storeName": "Test Store", "email": email, "platform": "Shopify", "password": "supersecret"},
    )
    return signup_res.get_json()


def test_track_pageview_creates_session_and_event(client, app):
    session_data = _signup_and_verify(client)
    site_id = session_data["user"]["siteId"]

    res = client.post(
        "/api/event",
        json={"site_id": site_id, "session_key": "visitor-1", "type": "pageview", "url": "https://store.com/"},
    )
    assert res.status_code == 201

    from app.models import TrackingSession, TrafficEvent

    with app.app_context():
        assert TrackingSession.query.count() == 1
        assert TrafficEvent.query.count() == 1
        assert TrafficEvent.query.first().label == "legit"


def test_track_unknown_site_id_rejected(client):
    res = client.post(
        "/api/event",
        json={"site_id": "does-not-exist", "session_key": "v1", "type": "pageview", "url": "https://x.com"},
    )
    assert res.status_code == 404


def test_track_excess_clicks_flagged_suspicious(client, app):
    session_data = _signup_and_verify(client)
    site_id = session_data["user"]["siteId"]

    last_res = None
    for _ in range(10):
        last_res = client.post(
            "/api/event",
            json={"site_id": site_id, "session_key": "clicky", "type": "click", "url": "https://store.com/"},
        )
    assert last_res.status_code == 201

    from app.models import TrafficEvent

    with app.app_context():
        labels = [e.label for e in TrafficEvent.query.order_by(TrafficEvent.id).all()]
        assert "suspicious" in labels


def test_dashboard_requires_auth(client):
    res = client.get("/api/dashboard/summary")
    assert res.status_code == 401


def test_dashboard_summary_and_events_after_traffic(client, app):
    session_data = _signup_and_verify(client)
    site_id = session_data["user"]["siteId"]
    token = session_data["accessToken"]

    client.post(
        "/api/event",
        json={"site_id": site_id, "session_key": "v2", "type": "pageview", "url": "https://store.com/"},
    )
    client.post("/api/honeypot", json={"site_id": site_id, "session_key": "bot-x", "field_name": "trap_link"})

    headers = {"Authorization": f"Bearer {token}"}
    summary_res = client.get("/api/dashboard/summary", headers=headers)
    assert summary_res.status_code == 200
    body = summary_res.get_json()
    assert body["botsCaught"] == 1
    assert body["legitClicks"] == 1

    events_res = client.get("/api/dashboard/events", headers=headers)
    assert events_res.status_code == 200
    assert len(events_res.get_json()["events"]) == 2

    script_res = client.get("/api/dashboard/script", headers=headers)
    assert script_res.status_code == 200
    assert site_id in script_res.get_json()["snippet"]
