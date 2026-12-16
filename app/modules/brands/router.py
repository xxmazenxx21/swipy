import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.pagination import Page, PageParams
from app.common.schemas import SearchText
from app.core.database import get_db
from app.modules.brands import service
from app.modules.brands.dependencies import require_brand_user
from app.modules.brands.models import Brand
from app.modules.brands.schemas import BrandCreate, BrandPublic, BrandResponse, BrandUpdate
from app.modules.users.models import User

router = APIRouter(prefix="/brands", tags=["brands"])

DbSession = Annotated[AsyncSession, Depends(get_db)]
BrandUser = Annotated[User, Depends(require_brand_user)]

# --- Dashboard (role=brand). Must stay above "/{brand_id}", which would match "me". ---


@router.post("/me", status_code=status.HTTP_201_CREATED, response_model=BrandResponse)
async def create_my_brand(data: BrandCreate, current_user: BrandUser, db: DbSession) -> Brand:
    return await service.create_brand(db, current_user.id, data)


@router.get("/me", response_model=BrandResponse)
async def get_my_brand(current_user: BrandUser, db: DbSession) -> Brand:
    return await service.get_own_brand(db, current_user.id)


@router.patch("/me", response_model=BrandResponse)
async def update_my_brand(data: BrandUpdate, current_user: BrandUser, db: DbSession) -> Brand:
    return await service.update_brand(db, current_user.id, data)


# --- Public ---


@router.get("")
async def list_brands(
    pagination: PageParams,
    db: DbSession,
    search: Annotated[SearchText | None, Query()] = None,
) -> Page[BrandPublic]:
    return await service.list_public_brands(db, pagination, search)


@router.get("/{brand_id}", response_model=BrandPublic)
async def get_brand(brand_id: uuid.UUID, db: DbSession) -> Brand:
    return await service.get_public_brand(db, brand_id)
