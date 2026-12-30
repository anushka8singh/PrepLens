"""add session topics

Revision ID: 3c7a90e5d214
Revises: 8e2f6d41b7c3
Create Date: 2026-12-30 21:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = '3c7a90e5d214'
down_revision: str | Sequence[str] | None = '8e2f6d41b7c3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('sessions', sa.Column('topics', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column('sessions', 'topics')
