import asyncio
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.errors import violated_constraint
from app.core.security import hash_password
from app.modules.users.models import Role, User
from app.modules.users.schemas import UserCreate


async def get_by_id(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await db.get(User, user_id)


async def get_by_email(db: AsyncSession, email: str) -> User | None:
    """`email` must already be lowercase (the `Email` schema type does this)."""
    return await db.scalar(select(User).where(User.email == email))


async def create_user(db: AsyncSession, data: UserCreate, role: Role) -> User:
    """Insert a user without committing, so callers can add to the transaction."""
    user = User(
        email=data.email,
        password_hash=await asyncio.to_thread(hash_password, data.password),
        name=data.name,
        phone=data.phone,
        avatar_url=str(data.avatar_url) if data.avatar_url else None,
        address=data.address,
        latitude=data.latitude,
        longitude=data.longitude,
        role=role,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        # Rely on the unique constraints instead of checking first: a separate
        # check would let two simultaneous signups through.
        await db.rollback()
        constraint = violated_constraint(exc)
        if constraint == "ix_users_email":
            raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered") from exc
        if constraint == "uq_users_phone":
            raise HTTPException(status.HTTP_409_CONFLICT, "Phone already registered") from exc
        raise
    return user
