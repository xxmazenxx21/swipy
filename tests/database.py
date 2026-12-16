"""The `swipe_test` database, used by the tests and by scripts/refresh_doc_examples.py."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app import models  # noqa: F401  (registers every table on Base.metadata)
from app.core.config import settings
from app.core.database import Base

TEST_DATABASE = "swipe_test"


async def _create_database_if_missing() -> None:
    engine = create_async_engine(settings.database_url, isolation_level="AUTOCOMMIT")
    async with engine.connect() as connection:
        exists = await connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": TEST_DATABASE}
        )
        if not exists:
            await connection.execute(text(f'CREATE DATABASE "{TEST_DATABASE}"'))
    await engine.dispose()


@asynccontextmanager
async def open_test_engine() -> AsyncIterator[AsyncEngine]:
    """Engine on the test database, with empty tables that are dropped afterwards."""
    await _create_database_if_missing()
    engine = create_async_engine(make_url(settings.database_url).set(database=TEST_DATABASE))
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)  # leftovers of an aborted run
        await connection.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
    await engine.dispose()
