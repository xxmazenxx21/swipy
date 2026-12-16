"""add waist sizes 26 to 31

Revision ID: 8de27d7f2846
Revises: 437d233c0319
Create Date: 2026-12-16 17:13:38.939180

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8de27d7f2846'
down_revision: Union[str, Sequence[str], None] = '437d233c0319'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_SIZES = ('26', '27', '28', '29', '30', '31')

previous_size_enum = sa.Enum(
    'XS', 'S', 'M', 'L', 'XL', 'XXL',
    '32', '33', '34', '35', '36', '37', '38', '39', '40', '41', '42', '43', '44', '45', '46',
    'ONE_SIZE',
    name='size',
)


def upgrade() -> None:
    """Upgrade schema."""
    # Each value goes right before '32', so the type stays sorted smallest to largest.
    for size in NEW_SIZES:
        op.execute(f"ALTER TYPE size ADD VALUE '{size}' BEFORE '32'")


def downgrade() -> None:
    """Downgrade schema."""
    # Postgres cannot drop enum values, so rebuild the type without them.
    # Fails, changing nothing, if a variant still uses one of the removed sizes.
    op.execute('ALTER TYPE size RENAME TO size_old')
    previous_size_enum.create(op.get_bind())
    op.execute('ALTER TABLE product_variants ALTER COLUMN size TYPE size USING size::text::size')
    op.execute('DROP TYPE size_old')
