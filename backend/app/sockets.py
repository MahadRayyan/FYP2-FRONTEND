from flask_jwt_extended import decode_token
from flask_socketio import join_room

from app.extensions import socketio, db
from app.models import User


@socketio.on("connect")
def handle_connect():
    # Auth happens on 'join', not here — matches frontend's
    # useLiveTraffic.js, which connects first then emits 'join' with the
    # token once connected.
    pass


@socketio.on("join")
def handle_join(data):
    """
    Frontend: socket.emit("join", { siteId, token }, ack).
    Verifies the JWT and that it belongs to the user owning siteId, then
    puts this socket in a room named after the site_id so /api/event and
    /api/honeypot can broadcast `new_event` only to that client.
    """
    data = data or {}
    site_id = data.get("siteId")
    token = data.get("token")

    if not site_id or not token:
        return {"ok": False, "error": "Missing siteId or token."}

    try:
        decoded = decode_token(token)
    except Exception:
        return {"ok": False, "error": "Invalid or expired token."}

    user = db.session.get(User, int(decoded["sub"]))
    if not user or user.site_id != site_id:
        return {"ok": False, "error": "Token does not match siteId."}

    join_room(site_id)
    return {"ok": True}
