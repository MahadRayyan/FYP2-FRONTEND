# eventlet.monkey_patch() MUST run before any other imports (stdlib socket/
# threading/ssl, and anything that imports them, like Flask-SQLAlchemy) —
# this is why it's the very first thing in the file, ahead of even
# load_dotenv(). Getting this ordering wrong is the #1 cause of eventlet
# behaving strangely, so don't move it down "to keep imports tidy."
import eventlet

eventlet.monkey_patch()

import os

from dotenv import load_dotenv

load_dotenv()

from app import create_app
from app.extensions import socketio

app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    # socketio.run, with eventlet installed and SocketIO(async_mode="eventlet"),
    # automatically serves both plain HTTP (/api/*) and the /socket.io/
    # WebSocket endpoint through eventlet's own WSGI server — this is what
    # correctly supports a direct (non-polling-first) WebSocket connection,
    # which is what the frontend's socket.io-client requests. Matches the
    # frontend's vite proxy, which points both at :5000.
    #
    # use_reloader=False: Flask's auto-reloader re-execs the process in a
    # subprocess, which conflicts with eventlet's monkey-patching. Restart
    # `python run.py` manually after code changes instead.
    socketio.run(
        app,
        host="127.0.0.1",
        port=port,
        debug=(app.config["APP_ENV"] == "development"),
        use_reloader=False,
    )
