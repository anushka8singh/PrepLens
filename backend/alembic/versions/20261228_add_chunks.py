"""add chunks

Revision ID: 5b1c0c2f7a9e
Revises: f4aabb953c59
Create Date: 2026-12-28 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR


revision: str = '5b1c0c2f7a9e'
down_revision: str | Sequence[str] | None = 'f4aabb953c59'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS vector')
    op.create_table(
        'chunks',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('repo_id', sa.Uuid(), nullable=False),
        sa.Column('file_path', sa.String(), nullable=False),
        sa.Column('start_line', sa.Integer(), nullable=False),
        sa.Column('end_line', sa.Integer(), nullable=False),
        sa.Column('symbol', sa.String(), nullable=True),
        sa.Column('code', sa.String(), nullable=False),
        sa.Column('embedding', VECTOR(768), nullable=True),
        sa.ForeignKeyConstraint(['repo_id'], ['repos.id'], name=op.f('fk_chunks_repo_id_repos'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_chunks')),
        sa.UniqueConstraint('repo_id', 'file_path', 'start_line', name=op.f('uq_chunks_repo_id_file_path_start_line')),
    )


def downgrade() -> None:
    op.drop_table('chunks')
    op.execute('DROP EXTENSION IF EXISTS vector')
