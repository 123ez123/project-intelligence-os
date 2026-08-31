"""HN, Reddit and persistent discovery scheduler

Revision ID: 20260901_0011
Revises: 20260831_0010
Create Date: 2026-09-01
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260901_0011"
down_revision: str | None = "20260831_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "scheduled_tasks",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("task_key", sa.String(length=160), nullable=False),
        sa.Column(
            "source",
            sa.Enum(
                "GITHUB",
                "HACKER_NEWS",
                "REDDIT",
                "MANUAL_URL",
                name="scheduled_task_source_type",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_enqueued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "task_key", name="uq_scheduled_tasks_owner_key"),
        sa.CheckConstraint("interval_seconds >= 300", name="ck_scheduled_tasks_interval"),
    )
    op.create_index(
        "idx_scheduled_tasks_due", "scheduled_tasks", ["enabled", "next_run_at"]
    )


def downgrade() -> None:
    op.drop_index("idx_scheduled_tasks_due", table_name="scheduled_tasks")
    op.drop_table("scheduled_tasks")
