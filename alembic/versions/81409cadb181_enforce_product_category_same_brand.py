"""enforce product category same brand

Revision ID: 81409cadb181
Revises: 0408d32a4410
Create Date: 2026-12-16 16:56:14.589583

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '81409cadb181'
down_revision: Union[str, Sequence[str], None] = '0408d32a4410'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_unique_constraint('uq_brand_categories_id_brand_id', 'brand_categories', ['id', 'brand_id'])
    op.drop_constraint(op.f('fk_products_category_id_brand_categories'), 'products', type_='foreignkey')
    op.create_foreign_key('fk_products_category_id_brand_id_brand_categories', 'products', 'brand_categories', ['category_id', 'brand_id'], ['id', 'brand_id'], ondelete='RESTRICT')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('fk_products_category_id_brand_id_brand_categories', 'products', type_='foreignkey')
    op.create_foreign_key(op.f('fk_products_category_id_brand_categories'), 'products', 'brand_categories', ['category_id'], ['id'], ondelete='RESTRICT')
    op.drop_constraint('uq_brand_categories_id_brand_id', 'brand_categories', type_='unique')
