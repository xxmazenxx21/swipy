"""Registry of every module's models. Add each new `models.py` here.

Relationships name their target as a string ("Brand"), so SQLAlchemy needs every
model imported before the first query. Each entry point imports this file:
`app/main.py`, `alembic/env.py` and anything in `scripts/` that uses the database.
"""

from app.modules.brands.models import Brand
from app.modules.categories.models import BrandCategory
from app.modules.products.models import Product, ProductImage, ProductVariant
from app.modules.users.models import RefreshToken, User

__all__ = [
    "Brand",
    "BrandCategory",
    "Product",
    "ProductImage",
    "ProductVariant",
    "RefreshToken",
    "User",
]
