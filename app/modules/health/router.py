from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.modules.health import service

router = APIRouter(prefix="/health", tags=["health"])


@router.get(
    "",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Database unreachable"}},
)
async def health(
    response: Response, db: Annotated[AsyncSession, Depends(get_db)]
) -> dict[str, str]:
    if await service.is_database_connected(db):
        return {"status": "ok", "database": "connected"}

    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "error", "database": "disconnected"}
