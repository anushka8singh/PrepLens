"""keep usage without user

Revision ID: c4e8b17f2a63
Revises: a61d3f0b9e27
Create Date: 2027-01-01 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4e8b17f2a63"
down_revision: str | Sequence[str] | None = "a61d3f0b9e27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FK = "fk_llm_usage_user_id_users"


def upgrade() -> None:
    op.alter_column("llm_usage", "user_id", existing_type=sa.Uuid(), nullable=True)
    op.drop_constraint(FK, "llm_usage", type_="foreignkey")
    op.create_foreign_key(FK, "llm_usage", "users", ["user_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.execute("DELETE FROM llm_usage WHERE user_id IS NULL")
    op.drop_constraint(FK, "llm_usage", type_="foreignkey")
    op.create_foreign_key(FK, "llm_usage", "users", ["user_id"], ["id"], ondelete="CASCADE")
    op.alter_column("llm_usage", "user_id", existing_type=sa.Uuid(), nullable=False)
