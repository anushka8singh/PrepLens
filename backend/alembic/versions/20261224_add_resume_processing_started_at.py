"""add resume processing started at

Revision ID: 948b582ebb77
Revises: 493b482a182d
Create Date: 2026-12-24 22:24:52.876664
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '948b582ebb77'
down_revision: str | Sequence[str] | None = '493b482a182d'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('resumes', sa.Column('processing_started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False))


def downgrade() -> None:
    op.drop_column('resumes', 'processing_started_at')
