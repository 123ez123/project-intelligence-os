"""Telegram local polling cursor

Revision ID: 20260902_0014
Revises: 20260901_0013
"""
from collections.abc import Sequence
from alembic import op
import sqlalchemy as sa

revision: str = "20260902_0014"
down_revision: str | None = "20260901_0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

def upgrade() -> None:
    op.create_table(
        "telegram_polling_cursors",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("next_offset", sa.BigInteger()),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", name="uq_telegram_polling_cursors_owner"),
    )

def downgrade() -> None:
    op.drop_table("telegram_polling_cursors")
