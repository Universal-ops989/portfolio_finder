"""Encryption for credentials stored in the database."""
import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.config import DATA_DIR, get_config


@lru_cache
def _fernet() -> Fernet:
    secret = get_config().secret_key
    if secret:
        key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
    else:
        key_file = DATA_DIR / "secret.key"
        if key_file.exists():
            key = key_file.read_bytes().strip()
        else:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            key = Fernet.generate_key()
            key_file.write_bytes(key)
    return Fernet(key)


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str | None:
    """Return the plaintext, or None when the token cannot be read with the current key."""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def mask(value: str) -> str:
    return f"****{value[-4:]}" if len(value) >= 8 else "****"
