"""add interview processing and usage columns

Revision ID: f4aabb953c59
Revises: 948b582ebb77
Create Date: 2026-12-24 23:04:27.032035
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'f4aabb953c59'
down_revision: str | Sequence[str] | None = '948b582ebb77'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('llm_usage', sa.Column('interview_id', sa.Uuid(), nullable=True))
    op.add_column('sessions', sa.Column('processing_started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))


def downgrade() -> None:
    op.drop_column('sessions', 'processing_started_at')
    op.drop_column('llm_usage', 'interview_id')
