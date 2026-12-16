from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import models  # noqa: F401  (relationships need every model loaded)
from app.api import api_router
from app.core.config import settings
from app.core.database import engine


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # The engine connects lazily on first use, so the API still boots (and the
    # health endpoint can report it) when the database is down.
    yield
    await engine.dispose()


app = FastAPI(title="Swipe API", debug=settings.debug, lifespan=lifespan)
app.include_router(api_router)
