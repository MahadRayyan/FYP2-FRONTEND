import logging

from flask import current_app
from flask_mail import Message

from app.extensions import mail

logger = logging.getLogger("adshield.email")


def send_otp_email(to_email, store_name, otp_code):
    """
    Sends the verification OTP. Rules.md #3 says pick one email approach and
    use it consistently — we use Flask-Mail (SMTP) as the default.

    Tradeoff: Flask-Mail/SMTP is simplest to explain in a viva and needs no
    third-party API key, but real delivery requires an SMTP account (e.g. a
    Gmail app password) in .env. If MAIL_USERNAME/MAIL_PASSWORD are unset,
    we deliberately skip the real send and log the OTP to the server console
    instead — this is what unblocks local dev/demo without email setup, and
    is separate from EXPOSE_DEV_OTP (which controls whether the frontend
    also gets shown the code directly).
    """
    subject = "Your AdShield AI verification code"
    body = (
        f"Hi {store_name},\n\n"
        f"Your AdShield AI verification code is: {otp_code}\n"
        f"This code expires in {current_app.config['OTP_EXPIRY_MINUTES']} minutes.\n\n"
        f"If you didn't request this, you can ignore this email.\n"
    )

    if not current_app.config.get("MAIL_CONFIGURED"):
        logger.warning("[DEV EMAIL — no SMTP configured] To: %s | OTP: %s", to_email, otp_code)
        return

    try:
        msg = Message(subject=subject, recipients=[to_email], body=body)
        mail.send(msg)
    except Exception:
        # Never let an email outage break signup — log it, the OTP is still
        # stored server-side and (in dev) returned via devOtp.
        logger.exception("Failed to send OTP email to %s", to_email)
