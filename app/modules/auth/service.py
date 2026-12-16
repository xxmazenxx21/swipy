import asyncio
import hmac
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.modules.auth.schemas import AuthResponse, LoginRequest, SignupRequest
from app.modules.users import service as users_service
from app.modules.users.models import RefreshToken, User
from app.modules.users.schemas import UserResponse

# Verified against when the email is unknown, so that login takes the same time
# whether or not the account exists.
_DUMMY_PASSWORD_HASH = security.hash_password("no-such-user")


def unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"}
    )


def ensure_active(user: User) -> None:
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is inactive")


async def signup(db: AsyncSession, data: SignupRequest) -> AuthResponse:
    user = await users_service.create_user(db, data, role=data.role)
    response = _issue_tokens(db, user)
    await db.commit()
    return response


async def login(db: AsyncSession, data: LoginRequest) -> AuthResponse:
    user = await users_service.get_by_email(db, data.email)
    password_hash = user.password_hash if user else _DUMMY_PASSWORD_HASH
    password_ok = await asyncio.to_thread(security.verify_password, data.password, password_hash)
    if user is None or not password_ok:
        raise unauthorized("Invalid email or password")
    ensure_active(user)

    response = _issue_tokens(db, user)
    await db.commit()
    return response


async def refresh(db: AsyncSession, token: str) -> AuthResponse:
    payload = _decode_refresh_token(token)

    # Lock the user so refreshes for one account run one at a time. Otherwise two
    # requests could both rotate the same token, or a new token could slip past
    # a concurrent "revoke all".
    user = await db.scalar(
        select(User).where(User.id == payload.user_id).with_for_update(key_share=True)
    )
    session = await db.scalar(
        select(RefreshToken)
        .where(RefreshToken.jti == payload.jti, RefreshToken.user_id == payload.user_id)
        .with_for_update()
    )
    if (
        user is None
        or session is None
        or not hmac.compare_digest(session.token_hash, security.sha256_hex(token))
    ):
        raise unauthorized("Invalid refresh token")

    if session.revoked_at is not None:
        # An already-used token came back: assume it was stolen, end every session.
        await _revoke_all_sessions(db, user.id)
        await db.commit()
        raise unauthorized("Invalid refresh token")

    now = datetime.now(UTC)
    if session.expires_at <= now:
        raise unauthorized("Invalid refresh token")
    ensure_active(user)

    session.revoked_at = now
    response = _issue_tokens(db, user)
    await db.commit()
    return response


async def logout(db: AsyncSession, token: str) -> None:
    """Revoke one session. Logging out twice is fine."""
    payload = _decode_refresh_token(token)
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.jti == payload.jti, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await db.commit()


def _issue_tokens(db: AsyncSession, user: User) -> AuthResponse:
    """Create a token pair and add its session row. The caller commits."""
    issued = security.create_refresh_token(user.id)
    db.add(
        RefreshToken(
            user_id=user.id,
            jti=issued.jti,
            token_hash=security.sha256_hex(issued.token),
            expires_at=issued.expires_at,
        )
    )
    return AuthResponse(
        access_token=security.create_access_token(user.id, user.role.value),
        refresh_token=issued.token,
        user=UserResponse.model_validate(user),
    )


async def _revoke_all_sessions(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def _decode_refresh_token(token: str) -> security.RefreshTokenPayload:
    try:
        return security.decode_refresh_token(token)
    except security.InvalidTokenError as exc:
        raise unauthorized("Invalid refresh token") from exc
