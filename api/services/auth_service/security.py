from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from pwdlib import PasswordHash

from services.auth_service.settings import (
    ACCESS_TOKEN_TTL_MINUTES,
    ALGORITHM,
    SECRET_KEY,
)

_password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Hash a password with Argon2id."""
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Check a password against its stored hash."""
    return _password_hash.verify(password, password_hash)


def create_access_token(user_id: UUID) -> str:
    """Issue a signed access token for a user."""
    issued_at = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=ACCESS_TOKEN_TTL_MINUTES),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> UUID:
    """Return the user id from a valid access token."""
    payload = jwt.decode(
        token,
        SECRET_KEY,
        algorithms=[ALGORITHM],
        options={"require": ["exp", "sub"]},
    )
    return UUID(payload["sub"])
