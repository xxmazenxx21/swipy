"""Password hashing and JWT helpers. Knows nothing about HTTP or the database."""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

TokenType = Literal["access", "refresh"]

_password_hash = PasswordHash.recommended()  # Argon2id


class InvalidTokenError(Exception):
    """The token is malformed, expired, wrongly signed or of the wrong type."""


@dataclass(frozen=True)
class AccessTokenPayload:
    user_id: uuid.UUID


@dataclass(frozen=True)
class RefreshTokenPayload:
    user_id: uuid.UUID
    jti: uuid.UUID


@dataclass(frozen=True)
class IssuedRefreshToken:
    token: str
    jti: uuid.UUID
    expires_at: datetime


# Argon2 is slow on purpose: call these two through `asyncio.to_thread`.
def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _password_hash.verify(password, password_hash)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def create_access_token(user_id: uuid.UUID, role: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "role": role,
            "type": "access",
            "iat": now,
            "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
        },
        settings.jwt_access_secret,
        algorithm=settings.jwt_algorithm,
    )


def create_refresh_token(user_id: uuid.UUID) -> IssuedRefreshToken:
    now = datetime.now(UTC)
    expires_at = now + timedelta(days=settings.refresh_token_expire_days)
    jti = uuid.uuid4()
    token = jwt.encode(
        {
            "sub": str(user_id),
            "type": "refresh",
            "jti": str(jti),
            "iat": now,
            "exp": expires_at,
        },
        settings.jwt_refresh_secret,
        algorithm=settings.jwt_algorithm,
    )
    return IssuedRefreshToken(token=token, jti=jti, expires_at=expires_at)


def decode_access_token(token: str) -> AccessTokenPayload:
    claims = _decode(token, settings.jwt_access_secret, "access", ["sub", "iat", "exp"])
    return AccessTokenPayload(user_id=_parse_uuid(claims["sub"]))


def decode_refresh_token(token: str) -> RefreshTokenPayload:
    claims = _decode(token, settings.jwt_refresh_secret, "refresh", ["sub", "jti", "iat", "exp"])
    return RefreshTokenPayload(
        user_id=_parse_uuid(claims["sub"]), jti=_parse_uuid(claims["jti"])
    )


def _decode(
    token: str, secret: str, expected_type: TokenType, required: list[str]
) -> dict[str, Any]:
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": required},
        )
    except jwt.InvalidTokenError as exc:
        raise InvalidTokenError(str(exc)) from exc
    if claims.get("type") != expected_type:
        raise InvalidTokenError("Wrong token type")
    return claims


def _parse_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise InvalidTokenError("Malformed claim") from exc
