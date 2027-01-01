"""add usage requests

Revision ID: a61d3f0b9e27
Revises: 3c7a90e5d214
Create Date: 2026-12-30 23:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'a61d3f0b9e27'
down_revision: str | Sequence[str] | None = '3c7a90e5d214'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('llm_usage', sa.Column('requests', sa.Integer(), server_default=sa.text('1'), nullable=False))
    op.create_index(op.f('ix_llm_usage_created_at'), 'llm_usage', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_llm_usage_created_at'), table_name='llm_usage')
    op.drop_column('llm_usage', 'requests')
