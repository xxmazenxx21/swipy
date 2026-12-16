"""Aggregates every module router under /api/v1."""

from fastapi import APIRouter

from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.brands.router import router as brands_router
from app.modules.categories.router import router as categories_router
from app.modules.health.router import router as health_router
from app.modules.products.router import router as products_router

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(brands_router)
api_router.include_router(categories_router)
api_router.include_router(products_router)
api_router.include_router(admin_router)
