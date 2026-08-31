"""RunningHub image tasks and generated assets

Revision ID: 20260831_0010
Revises: 20260831_0009
Create Date: 2026-08-31
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260831_0010"
down_revision: str | None = "20260831_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


asset_type = sa.Enum(
    "SOCIAL_COVER",
    "PROJECT_HEADER",
    name="generated_asset_type",
    native_enum=False,
)
asset_status = sa.Enum(
    "REQUESTED",
    "WAITING_APPROVAL",
    "QUEUED",
    "SUBMITTING",
    "SUBMIT_UNKNOWN",
    "RUNNING",
    "CANCEL_REQUESTED",
    "SUCCEEDED",
    "FAILED",
    "CANCELLED",
    name="generated_asset_status",
    native_enum=False,
)


def upgrade() -> None:
    op.create_table(
        "generated_assets",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("content_draft_id", sa.String(length=36), nullable=False),
        sa.Column("content_version_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("source_version_number", sa.Integer(), nullable=False),
        sa.Column("asset_type", asset_type, nullable=False),
        sa.Column("provider", sa.String(length=120), nullable=False),
        sa.Column("workflow", sa.String(length=200), nullable=True),
        sa.Column("provider_task_id", sa.String(length=200), nullable=True),
        sa.Column("request_id", sa.String(length=200), nullable=False),
        sa.Column("approval_request_id", sa.String(length=200), nullable=True),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("status", asset_status, nullable=False),
        sa.Column("result_url", sa.String(length=4096), nullable=True),
        sa.Column("storage_path", sa.String(length=2048), nullable=True),
        sa.Column("result_data", sa.JSON(), nullable=False),
        sa.Column("estimated_cost_cny", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("actual_cost_cny", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("error_code", sa.String(length=120), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "source_version_number > 0", name="ck_generated_assets_version_positive"
        ),
        sa.ForeignKeyConstraint(
            ["content_draft_id"], ["content_drafts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["content_version_id"], ["content_versions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["job_id"], ["system_jobs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", name="uq_generated_assets_job"),
        sa.UniqueConstraint(
            "owner_id", "request_id", name="uq_generated_assets_owner_request"
        ),
        sa.UniqueConstraint(
            "owner_id",
            "approval_request_id",
            name="uq_generated_assets_owner_approval_request",
        ),
        sa.UniqueConstraint(
            "provider", "provider_task_id", name="uq_generated_assets_provider_task"
        ),
    )
    op.create_index(
        "idx_generated_assets_draft_version_created",
        "generated_assets",
        ["content_draft_id", "source_version_number", "created_at"],
    )
    op.create_index(
        "idx_generated_assets_owner_status",
        "generated_assets",
        ["owner_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("idx_generated_assets_owner_status", table_name="generated_assets")
    op.drop_index(
        "idx_generated_assets_draft_version_created", table_name="generated_assets"
    )
    op.drop_table("generated_assets")
