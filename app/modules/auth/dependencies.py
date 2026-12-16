"""Route protection, the equivalent of Nest guards."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import InvalidTokenError, decode_access_token
from app.modules.auth.service import ensure_active, unauthorized
from app.modules.users import service as users_service
from app.modules.users.models import Role, User

bearer_scheme = HTTPBearer(auto_error=False)  # a missing token is handled below


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    if credentials is None:
        raise unauthorized("Not authenticated")
    try:
        payload = decode_access_token(credentials.credentials)
    except InvalidTokenError as exc:
        raise unauthorized("Invalid or expired token") from exc

    user = await users_service.get_by_id(db, payload.user_id)
    if user is None:
        raise unauthorized("Invalid or expired token")
    ensure_active(user)
    return user


def require_roles(*roles: Role) -> Callable[[User], Awaitable[User]]:
    """Usage: `current_user: User = Depends(require_roles(Role.BRAND))`.

    Checks the role in the database, not the token's `role` claim, so a role
    change applies immediately.
    """

    async def check_role(current_user: Annotated[User, Depends(get_current_user)]) -> User:
        if current_user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
        return current_user

    return check_role
