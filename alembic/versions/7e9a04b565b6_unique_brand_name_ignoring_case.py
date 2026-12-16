"""unique brand name ignoring case

Revision ID: 7e9a04b565b6
Revises: a0f16a6e2cde
Create Date: 2026-12-16 17:24:37.831281

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7e9a04b565b6'
down_revision: Union[str, Sequence[str], None] = 'a0f16a6e2cde'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_index('uq_brands_name_lower', 'brands', [sa.literal_column('lower(name)')], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('uq_brands_name_lower', table_name='brands')
