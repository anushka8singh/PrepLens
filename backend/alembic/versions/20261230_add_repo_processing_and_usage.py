"""add repo processing started at and usage repo id

Revision ID: 8e2f6d41b7c3
Revises: 5b1c0c2f7a9e
Create Date: 2026-12-30 15:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '8e2f6d41b7c3'
down_revision: str | Sequence[str] | None = '5b1c0c2f7a9e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('repos', sa.Column('processing_started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))
    op.add_column('llm_usage', sa.Column('repo_id', sa.Uuid(), nullable=True))


def downgrade() -> None:
    op.drop_column('llm_usage', 'repo_id')
    op.drop_column('repos', 'processing_started_at')
