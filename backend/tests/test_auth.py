def _signup(client, email="owner@store.com"):
    return client.post(
        "/api/auth/signup",
        json={"storeName": "Test Store", "email": email, "platform": "Shopify", "password": "supersecret"},
    )


def test_signup_success_returns_session_directly(client):
    """Email verification removed from FYP1 (explicit scope change, see
    Memory.md) -- signup now returns a usable session immediately, same
    shape as login."""
    res = _signup(client)
    assert res.status_code == 201
    body = res.get_json()
    assert "accessToken" in body
    assert body["user"]["storeName"] == "Test Store"
    assert "siteId" in body["user"]


def test_signup_duplicate_email_rejected(client):
    _signup(client)
    res = _signup(client)
    assert res.status_code == 409


def test_signup_auto_verifies_account(client, app):
    from app.models import User

    _signup(client)
    with app.app_context():
        user = User.query.filter_by(email="owner@store.com").first()
        assert user.email_verified is True


def test_login_succeeds_immediately_after_signup(client):
    _signup(client)
    res = client.post("/api/auth/login", json={"email": "owner@store.com", "password": "supersecret"})
    assert res.status_code == 200
    body = res.get_json()
    assert "accessToken" in body
    assert body["user"]["storeName"] == "Test Store"


def test_login_wrong_password_rejected(client):
    _signup(client)
    res = client.post("/api/auth/login", json={"email": "owner@store.com", "password": "wrongpassword"})
    assert res.status_code == 401


def test_login_unknown_email_rejected(client):
    res = client.post("/api/auth/login", json={"email": "nobody@nowhere.com", "password": "whatever1"})
    assert res.status_code == 401
