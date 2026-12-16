import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

DB_CHECK_TIMEOUT_SECONDS = 5


async def is_database_connected(db: AsyncSession) -> bool:
    try:
        async with asyncio.timeout(DB_CHECK_TIMEOUT_SECONDS):
            await db.execute(text("SELECT 1"))
    except Exception:
        # Deliberately broad: connection failures surface as OSError, TimeoutError,
        # asyncpg or SQLAlchemy errors, and all of them mean "not connected".
        logger.warning("Database health check failed", exc_info=True)
        return False
    return True
