from typing import Annotated

from fastapi import Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.brands import service
from app.modules.brands.models import Brand
from app.modules.users.models import Role, User

require_brand_user = require_roles(Role.BRAND)


async def get_current_brand(
    current_user: Annotated[User, Depends(require_brand_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Brand:
    """Guard for dashboard endpoints that need a completed, active brand profile.

    Usage: `brand: Brand = Depends(get_current_brand)`.
    """
    brand = await service.get_by_user_id(db, current_user.id)
    if brand is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Complete your brand profile first")
    if not brand.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Brand is suspended")
    return brand
