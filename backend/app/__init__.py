import logging

from flask import Flask

from app.config import Config
from app.extensions import db, jwt, cors, mail, socketio, limiter
from app.security import check_production_secrets, register_security_headers


def create_app(config_class=Config):
    app = Flask(__name__, static_folder="static")
    app.config.from_object(config_class)

    logging.basicConfig(level=logging.INFO)

    # FYP2 Phase 6: refuse to start in production with the placeholder
    # secrets from config.py / .env.example (anyone who knows the default
    # JWT secret could forge a login for any store owner).
    check_production_secrets(app)

    # --- extensions ---
    db.init_app(app)
    jwt.init_app(app)
    mail.init_app(app)
    app.config.setdefault("RATELIMIT_STORAGE_URI", app.config.get("RATELIMIT_STORAGE_URI", "memory://"))
    limiter.init_app(app)
    register_security_headers(app)

    # /api/event and /api/honeypot must accept requests from ANY origin —
    # they're called from the CLIENT's store domain (wherever the tracking
    # snippet is installed), not from our own frontend. Auth/dashboard
    # routes are restricted to FRONTEND_ORIGIN only.
    cors.init_app(
        app,
        resources={
            r"/api/auth/*": {"origins": app.config["FRONTEND_ORIGIN"]},
            r"/api/dashboard/*": {"origins": app.config["FRONTEND_ORIGIN"]},
            # allow_headers: "ngrok-skip-browser-warning" is sent by
            # embed.js so requests aren't swallowed by ngrok's free-tier
            # interstitial when the backend is exposed via an ngrok tunnel
            # for testing. Harmless to allow even when not using ngrok.
            r"/api/event": {"origins": "*", "allow_headers": ["Content-Type", "ngrok-skip-browser-warning"]},
            r"/api/honeypot": {"origins": "*", "allow_headers": ["Content-Type", "ngrok-skip-browser-warning"]},
            # FYP2: signed ingestion token endpoint, called by embed.js on
            # the customer's site (same reasoning as /api/event).
            r"/api/session-token": {"origins": "*", "allow_headers": ["Content-Type", "ngrok-skip-browser-warning"]},
            r"/api/integrations/*": {"origins": app.config["FRONTEND_ORIGIN"]},
            # /api/internal/* (n8n) gets no CORS at all: server-to-server only.
            r"/embed.js": {"origins": "*"},
            r"/e2.js": {"origins": "*"},
            r"/api/health": {"origins": "*"},
        },
    )
    socketio.init_app(app, cors_allowed_origins="*")

    # --- blueprints ---
    from app.routes.health import health_bp
    from app.routes.auth import auth_bp
    from app.routes.dashboard import dashboard_bp
    from app.routes.tracking import tracking_bp
    from app.routes.honeypot import honeypot_bp
    from app.routes.ml import ml_bp
    from app.routes.integrations import integrations_bp
    from app.routes.reports import reports_bp

    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(dashboard_bp, url_prefix="/api/dashboard")
    app.register_blueprint(tracking_bp)
    app.register_blueprint(honeypot_bp)
    app.register_blueprint(ml_bp, url_prefix="/api/dashboard/ml")
    app.register_blueprint(integrations_bp, url_prefix="/api/integrations")
    app.register_blueprint(reports_bp)

    # --- socket.io handlers ---
    from app import sockets  # noqa: F401 (registers handlers via decorators)

    # --- error handlers: consistent { "error": "message" } shape (Rules.md #7) ---
    @app.errorhandler(404)
    def not_found(e):
        return {"error": "Not found"}, 404

    @app.errorhandler(413)
    def too_large(e):
        return {"error": "Request body too large"}, 413

    @app.errorhandler(429)
    def rate_limited(e):
        return {"error": "Too many requests"}, 429

    @app.errorhandler(500)
    def server_error(e):
        app.logger.exception("Unhandled server error")
        return {"error": "Internal server error"}, 500

    with app.app_context():
        db.create_all()

    return app
