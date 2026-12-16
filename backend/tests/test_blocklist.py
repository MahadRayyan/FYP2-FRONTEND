def _signup_and_verify(client, email="owner@store.com"):
    signup_res = client.post(
        "/api/auth/signup",
        json={"storeName": "Test Store", "email": email, "platform": "Shopify", "password": "supersecret"},
    )
    return signup_res.get_json()


def test_honeypot_detection_auto_blocks_ip(client, app):
    session_data = _signup_and_verify(client)
    site_id = session_data["user"]["siteId"]
    token = session_data["accessToken"]

    client.post("/api/honeypot", json={"site_id": site_id, "session_key": "bot-1", "field_name": "trap_link"})

    headers = {"Authorization": f"Bearer {token}"}
    blocklist_res = client.get("/api/dashboard/blocklist", headers=headers)
    assert blocklist_res.status_code == 200
    entries = blocklist_res.get_json()["blockedIps"]
    assert len(entries) == 1
    assert entries[0]["reason"] == "auto_honeypot"
    # curl/test client default IP
    assert entries[0]["ip"] in ("127.0.0.1", "::1")


def test_blocked_ip_stops_further_tracking(client, app):
    session_data = _signup_and_verify(client)
    site_id = session_data["user"]["siteId"]
    token = session_data["accessToken"]
    headers = {"Authorization": f"Bearer {token}"}

    # trigger auto-block via honeypot
    client.post("/api/honeypot", json={"site_id": site_id, "session_key": "bot-2", "field_name": "trap_link"})

    # this same IP now tries to send a normal tracking event
    res = client.post(
        "/api/event",
        json={"site_id": site_id, "session_key": "bot-2-followup", "type": "pageview", "url": "https://x.com"},
    )
    assert res.status_code == 200
    assert res.get_json()["blocked"] is True

    from app.models import TrafficEvent

    with app.app_context():
        # only the honeypot's own "bot" event should exist — the follow-up
        # pageview must NOT have created a new TrafficEvent
        events = TrafficEvent.query.filter_by(session_id=None).all()
        pageviews = [e for e in TrafficEvent.query.all() if e.type == "pageview"]
        assert len(pageviews) == 0


def test_manual_block_and_unblock(client, app):
    session_data = _signup_and_verify(client)
    token = session_data["accessToken"]
    headers = {"Authorization": f"Bearer {token}"}

    add_res = client.post("/api/dashboard/blocklist", json={"ip": "203.0.113.5"}, headers=headers)
    assert add_res.status_code == 201
    block_id = add_res.get_json()["id"]

    list_res = client.get("/api/dashboard/blocklist", headers=headers)
    assert len(list_res.get_json()["blockedIps"]) == 1

    del_res = client.delete(f"/api/dashboard/blocklist/{block_id}", headers=headers)
    assert del_res.status_code == 200

    list_res_2 = client.get("/api/dashboard/blocklist", headers=headers)
    assert len(list_res_2.get_json()["blockedIps"]) == 0


def test_manual_block_rejects_invalid_ip(client, app):
    session_data = _signup_and_verify(client)
    token = session_data["accessToken"]
    headers = {"Authorization": f"Bearer {token}"}

    res = client.post("/api/dashboard/blocklist", json={"ip": "not-an-ip"}, headers=headers)
    assert res.status_code == 400
