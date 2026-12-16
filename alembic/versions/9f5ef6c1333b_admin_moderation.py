"""admin moderation

Revision ID: 9f5ef6c1333b
Revises: 7e9a04b565b6
Create Date: 2026-12-16 18:06:03.992765

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9f5ef6c1333b'
down_revision: Union[str, Sequence[str], None] = '7e9a04b565b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('brands', sa.Column('suspension_reason', sa.Text(), nullable=True))
    op.add_column('products', sa.Column('hidden_by_admin', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('products', sa.Column('hidden_reason', sa.Text(), nullable=True))
    op.add_column('users', sa.Column('suspension_reason', sa.Text(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('users', 'suspension_reason')
    op.drop_column('products', 'hidden_reason')
    op.drop_column('products', 'hidden_by_admin')
    op.drop_column('brands', 'suspension_reason')
