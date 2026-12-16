"""product variant size enum

Revision ID: 437d233c0319
Revises: 81409cadb181
Create Date: 2026-12-16 17:04:52.470785

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '437d233c0319'
down_revision: Union[str, Sequence[str], None] = '81409cadb181'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

size_enum = sa.Enum(
    'XS', 'S', 'M', 'L', 'XL', 'XXL',
    '32', '33', '34', '35', '36', '37', '38', '39', '40', '41', '42', '43', '44', '45', '46',
    'ONE_SIZE',
    name='size',
)


def upgrade() -> None:
    """Upgrade schema."""
    # Written by hand: autogenerate neither creates the type nor casts the column.
    # Fails, changing nothing, if a row holds a size that is not in the enum.
    size_enum.create(op.get_bind())
    op.alter_column('product_variants', 'size',
               existing_type=sa.VARCHAR(length=20),
               type_=size_enum,
               existing_nullable=False,
               postgresql_using='size::size')


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column('product_variants', 'size',
               existing_type=size_enum,
               type_=sa.VARCHAR(length=20),
               existing_nullable=False,
               postgresql_using='size::varchar(20)')
    size_enum.drop(op.get_bind())
