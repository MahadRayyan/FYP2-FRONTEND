"""FYP2 Phase 6 — app-wide security settings (docs/SECURITY.md §4)."""
from flask import redirect, request

PLACEHOLDER_SECRETS = {
    "dev-secret-not-for-production",
    "dev-jwt-secret-not-for-production",
    "change-me-in-production",
    "change-me-too",
}
MIN_SECRET_LENGTH = 32


def check_production_secrets(app):
    """FYP1 shipped default SECRET_KEY / JWT_SECRET_KEY values in config.py
    and in a committed .env. If production ever ran with them, anyone could
    mint a valid dashboard JWT for any user id. Fail fast instead."""
    if app.config.get("APP_ENV") != "production" or app.config.get("TESTING"):
        return
    problems = []
    for key in ("SECRET_KEY", "JWT_SECRET_KEY"):
        value = app.config.get(key) or ""
        if value in PLACEHOLDER_SECRETS or len(value) < MIN_SECRET_LENGTH:
            problems.append(key)
    if problems:
        raise RuntimeError(
            "Refusing to start in production with placeholder or short secrets: "
            + ", ".join(problems)
            + f". Set each to a random value of at least {MIN_SECRET_LENGTH} characters "
            "(python -c \"import secrets; print(secrets.token_urlsafe(48))\")."
        )


def register_security_headers(app):
    @app.before_request
    def _force_https():
        if not app.config.get("FORCE_HTTPS"):
            return None
        # Behind Render/Cloudflare TLS terminates at the proxy, which sets
        # X-Forwarded-Proto. Only plain-HTTP requests are redirected.
        proto = request.headers.get("X-Forwarded-Proto", request.scheme)
        if proto == "http" and request.method in ("GET", "HEAD"):
            return redirect(request.url.replace("http://", "https://", 1), code=301)
        return None

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if app.config.get("FORCE_HTTPS"):
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp
