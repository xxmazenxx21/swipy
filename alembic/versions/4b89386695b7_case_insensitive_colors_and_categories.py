"""case insensitive colors and categories

Revision ID: 4b89386695b7
Revises: 9f5ef6c1333b
Create Date: 2026-12-16 18:20:05.968027

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4b89386695b7'
down_revision: Union[str, Sequence[str], None] = '9f5ef6c1333b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(op.f('uq_brand_categories_brand_id_name'), 'brand_categories', type_='unique')
    op.create_index('uq_brand_categories_brand_id_name_lower', 'brand_categories', ['brand_id', sa.literal_column('lower(name)')], unique=True)
    op.drop_constraint(op.f('uq_product_variants_product_id_size_color'), 'product_variants', type_='unique')
    op.create_index('uq_product_variants_product_id_size_color_lower', 'product_variants', ['product_id', 'size', sa.literal_column('lower(color)')], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('uq_product_variants_product_id_size_color_lower', table_name='product_variants')
    op.create_unique_constraint(op.f('uq_product_variants_product_id_size_color'), 'product_variants', ['product_id', 'size', 'color'], postgresql_nulls_not_distinct=False)
    op.drop_index('uq_brand_categories_brand_id_name_lower', table_name='brand_categories')
    op.create_unique_constraint(op.f('uq_brand_categories_brand_id_name'), 'brand_categories', ['brand_id', 'name'], postgresql_nulls_not_distinct=False)
