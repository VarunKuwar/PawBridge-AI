"""Authentication helpers: PIN hashing and short-lived signed session_auth_token."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from backend.config import settings


def normalize_phone(phone: str) -> str:
    """Normalize phone numbers to last 10 digits with +91 prefix when Indian mobile."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    if phone.strip().startswith("+"):
        return f"+{digits}"
    return digits


def hash_pin(pin: str) -> str:
    """Hash a 4-digit verification PIN using bcrypt."""
    return bcrypt.hashpw(pin.encode("utf-8"), bcrypt.gensalt(rounds=8)).decode("utf-8")


def verify_pin(pin: str, pin_hash: str) -> bool:
    """Verify a plaintext PIN against its stored bcrypt hash."""
    if not pin or not pin_hash:
        return False
    try:
        return bcrypt.checkpw(pin.encode("utf-8"), pin_hash.encode("utf-8"))
    except ValueError:
        return False


def create_session_token(adopter_id: int, phone: str, full_name: str) -> str:
    """Issue a short-lived signed JWT session_auth_token for an authenticated adopter."""
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(adopter_id),
        "adopter_id": adopter_id,
        "phone": phone,
        "full_name": full_name,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=settings.session_token_ttl_seconds)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_session_token(token: str) -> dict[str, Any]:
    """Decode and validate a session_auth_token. Raises jwt.PyJWTError on invalid/expired."""
    if not token or not token.strip():
        raise jwt.InvalidTokenError("Missing session_auth_token")
    payload = jwt.decode(token.strip(), settings.jwt_secret, algorithms=["HS256"])
    if "adopter_id" not in payload:
        raise jwt.InvalidTokenError("Token missing adopter_id claim")
    return payload
