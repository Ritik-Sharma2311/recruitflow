"""
Symmetric encryption for secrets stored in the database (LinkedIn access
tokens). Uses Fernet (AES-128-CBC + HMAC) with a key derived from SECRET_KEY,
so a leaked database dump alone doesn't reveal the tokens.
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _fernet() -> Fernet:
    key = hashlib.sha256(("token-encryption:" + settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("Stored secret could not be decrypted (was SECRET_KEY changed?)") from exc
