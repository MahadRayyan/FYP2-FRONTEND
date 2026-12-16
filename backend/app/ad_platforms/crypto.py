"""Encrypt OAuth tokens at rest (Rules.md #11). Uses Fernet (AES-128-CBC +
HMAC-SHA256) from `cryptography`, which FYP1 already depends on."""
from cryptography.fernet import Fernet, InvalidToken
from flask import current_app


class TokenCryptoError(RuntimeError):
    pass


def _fernet():
    key = current_app.config.get("AD_TOKEN_ENCRYPTION_KEY")
    if not key:
        raise TokenCryptoError(
            "AD_TOKEN_ENCRYPTION_KEY is not set. Generate one with: "
            "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"")
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt(plaintext):
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext):
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise TokenCryptoError("Stored token could not be decrypted (wrong AD_TOKEN_ENCRYPTION_KEY?)") from exc
