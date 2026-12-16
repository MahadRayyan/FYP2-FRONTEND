from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager
from flask_cors import CORS
from flask_mail import Mail
from flask_socketio import SocketIO

db = SQLAlchemy()
jwt = JWTManager()
cors = CORS()
mail = Mail()
# async_mode="eventlet" — required for correctly handling a direct
# WebSocket connection (no polling handshake first), which is what the
# frontend's socket.io-client requests (transports: ["websocket","polling"]).
# "threading" mode only reliably supports polling-then-upgrade; a raw
# Werkzeug dev server can't complete a cold WebSocket handshake, which
# surfaced as "AssertionError: write() before start_response".
socketio = SocketIO(cors_allowed_origins="*", async_mode="eventlet")

# --- FYP2 Phase 6: rate limiting -------------------------------------------
# key_func uses the FIXED get_client_ip, so a forged X-Forwarded-For header
# cannot be used to dodge the per-IP limits. Limits are attached per route
# (routes/tracking.py, routes/honeypot.py, routes/auth.py); there is no
# global default so FYP1's dashboard endpoints are unaffected.
from flask_limiter import Limiter  # noqa: E402


def _limiter_key():
    from flask import request

    from app.services.request_utils import get_client_ip

    return get_client_ip(request)


limiter = Limiter(key_func=_limiter_key, default_limits=[], headers_enabled=True)
