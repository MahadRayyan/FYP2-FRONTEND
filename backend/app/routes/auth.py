from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import create_access_token
from email_validator import validate_email, EmailNotValidError

from app.extensions import db, limiter
from app.models import User

auth_bp = Blueprint("auth", __name__)

PLATFORMS = {"Shopify", "WooCommerce", "WordPress", "Other"}

# --------------------------------------------------------------------------
# Scope change (explicit, deliberate — see Memory.md "Email verification
# removed from FYP1"): this deviates from PRD.md's "Must-have" wording and
# its literal success criteria ("Signup -> email verification -> login flow
# works end-to-end; unverified users cannot log in"). Flagged there and
# here, not silently dropped. Accounts are created already-verified and
# /api/auth/signup now returns a session token directly, matching
# /api/auth/login's response shape -- no separate verify step exists
# anymore on the backend. The verify-otp / resend-otp endpoints and the
# User model's otp_* columns were left in place (unused) rather than torn
# out, since removing DB columns without a migration tool is higher-risk
# than just not calling them -- see Known Issues in Memory.md.
# --------------------------------------------------------------------------


def _error(message, status, **extra):
    body = {"error": message}
    body.update(extra)
    return jsonify(body), status


@auth_bp.post("/signup")
@limiter.limit(lambda: current_app.config["RATELIMIT_LOGIN_PER_IP"])  # FYP2: slow down mass sign-ups
def signup():
    data = request.get_json(silent=True) or {}
    store_name = (data.get("storeName") or "").strip()
    email = (data.get("email") or "").strip().lower()
    platform = (data.get("platform") or "Other").strip()
    password = data.get("password") or ""

    if not store_name:
        return _error("Store name is required.", 400)
    if platform not in PLATFORMS:
        platform = "Other"
    if len(password) < 8:
        return _error("Password must be at least 8 characters.", 400)

    try:
        valid = validate_email(email, check_deliverability=False)
        email = valid.normalized
    except EmailNotValidError:
        return _error("Enter a valid email address.", 400)

    # Tradeoff (Rules.md #6): revealing "email already registered" here is a
    # minor account-enumeration surface. Defaulting to a clear message for
    # UX/viva-clarity reasons; switch to a generic message if you want
    # stricter enumeration resistance.
    if User.query.filter_by(email=email).first():
        return _error("An account with this email already exists.", 409)

    user = User(store_name=store_name, email=email, platform=platform, email_verified=True)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    token = create_access_token(identity=str(user.id))
    return jsonify({"accessToken": token, "user": user.to_public_dict()}), 201


@auth_bp.post("/login")
@limiter.limit(lambda: current_app.config["RATELIMIT_LOGIN_PER_IP"])  # FYP2: password-guessing brake
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    user = User.query.filter_by(email=email).first()

    # Generic message for wrong email vs wrong password (Rules.md #6).
    if not user or not user.check_password(password):
        return _error("Invalid email or password.", 401)

    token = create_access_token(identity=str(user.id))
    return jsonify({"accessToken": token, "user": user.to_public_dict()}), 200
