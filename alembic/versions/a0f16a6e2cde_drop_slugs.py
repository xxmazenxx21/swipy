"""drop slugs

Revision ID: a0f16a6e2cde
Revises: 8de27d7f2846
Create Date: 2026-12-16 17:16:39.972386

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a0f16a6e2cde'
down_revision: Union[str, Sequence[str], None] = '8de27d7f2846'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_index(op.f('ix_brands_slug'), table_name='brands')
    op.drop_column('brands', 'slug')
    op.drop_constraint(op.f('uq_products_brand_id_slug'), 'products', type_='unique')
    op.drop_column('products', 'slug')


def downgrade() -> None:
    """Downgrade schema."""
    # The old slugs are gone. Existing rows get their id, which is unique and url-safe.
    op.add_column('products', sa.Column('slug', sa.VARCHAR(length=220), nullable=True))
    op.execute('UPDATE products SET slug = id::text')
    op.alter_column('products', 'slug', nullable=False)
    op.create_unique_constraint(op.f('uq_products_brand_id_slug'), 'products', ['brand_id', 'slug'])
    op.add_column('brands', sa.Column('slug', sa.VARCHAR(length=140), nullable=True))
    op.execute('UPDATE brands SET slug = id::text')
    op.alter_column('brands', 'slug', nullable=False)
    op.create_index(op.f('ix_brands_slug'), 'brands', ['slug'], unique=True)
