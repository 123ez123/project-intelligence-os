"""Phase 0 foundation tables

Revision ID: 20260831_0001
Revises:
Create Date: 2026-08-31
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260831_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


project_status = sa.Enum(
    "NEW",
    "WATCHING",
    "SAVED",
    "TEST_QUEUED",
    "TESTING",
    "TESTED",
    "ADOPTED",
    "CONTENT_READY",
    "PUBLISHED",
    "IGNORED",
    "REJECTED",
    name="project_status",
    native_enum=False,
)
source_type = sa.Enum(
    "GITHUB", "HACKER_NEWS", "REDDIT", "MANUAL_URL", name="source_type", native_enum=False
)
job_type = sa.Enum(
    "DISCOVERY", "RESEARCH", "TEST", "CONTENT", "IMAGE", name="job_type", native_enum=False
)
job_status = sa.Enum(
    "QUEUED",
    "RUNNING",
    "WAITING_APPROVAL",
    "SUCCEEDED",
    "FAILED",
    "CANCELLED",
    name="job_status",
    native_enum=False,
)
budget_event_type = sa.Enum(
    "RESERVED", "CONSUMED", "RELEASED", "ADJUSTED", name="budget_event_type", native_enum=False
)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_table(
        "projects",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("canonical_url", sa.String(length=2048), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", project_status, nullable=False),
        sa.Column("favorite", sa.Boolean(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "canonical_url", name="uq_projects_owner_canonical_url"),
    )
    op.create_index("idx_projects_canonical_url", "projects", ["canonical_url"], unique=False)
    op.create_index("idx_projects_owner_status", "projects", ["owner_id", "status"], unique=False)

    op.create_table(
        "system_jobs",
        sa.Column("owner_id", sa.String(length=36), nullable=True),
        sa.Column("job_type", job_type, nullable=False),
        sa.Column("status", job_status, nullable=False),
        sa.Column("request_id", sa.String(length=200), nullable=False),
        sa.Column("dedupe_key", sa.String(length=500), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(length=120), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("estimated_cost_cny", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("actual_cost_cny", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dedupe_key", name="uq_system_jobs_dedupe_key"),
        sa.UniqueConstraint("request_id", name="uq_system_jobs_request_id"),
    )
    op.create_index("idx_system_jobs_lease", "system_jobs", ["status", "lease_expires_at"], unique=False)
    op.create_index("idx_system_jobs_status_created", "system_jobs", ["status", "created_at"], unique=False)

    op.create_table(
        "project_sources",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("source", source_type, nullable=False),
        sa.Column("source_external_id", sa.String(length=500), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=False),
        sa.Column("author", sa.String(length=500), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_metadata", sa.JSON(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "owner_id", "source", "source_external_id", name="uq_project_sources_owner_source_external_id"
        ),
    )
    op.create_index(
        "idx_project_sources_project_discovered",
        "project_sources",
        ["project_id", "discovered_at"],
        unique=False,
    )

    op.create_table(
        "project_metric_snapshots",
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stars", sa.Integer(), nullable=True),
        sa.Column("forks", sa.Integer(), nullable=True),
        sa.Column("open_issues", sa.Integer(), nullable=True),
        sa.Column("mentions_count", sa.Integer(), nullable=False),
        sa.Column("sources_count", sa.Integer(), nullable=False),
        sa.Column("raw_metrics", sa.JSON(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_metric_snapshots_project_captured",
        "project_metric_snapshots",
        ["project_id", "captured_at"],
        unique=False,
    )

    op.create_table(
        "provider_usage",
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("provider", sa.String(length=120), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=True),
        sa.Column("input_tokens", sa.BigInteger(), nullable=True),
        sa.Column("output_tokens", sa.BigInteger(), nullable=True),
        sa.Column("request_count", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_cny", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("actual_cost_cny", sa.Numeric(precision=12, scale=4), nullable=True),
        sa.Column("reference_type", sa.String(length=80), nullable=True),
        sa.Column("reference_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_provider_usage_created", "provider_usage", ["created_at"], unique=False)
    op.create_index(
        "idx_provider_usage_reference", "provider_usage", ["reference_type", "reference_id"], unique=False
    )

    op.create_table(
        "budget_events",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", budget_event_type, nullable=False),
        sa.Column("amount_cny", sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["system_jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_budget_events_user_created", "budget_events", ["user_id", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("idx_budget_events_user_created", table_name="budget_events")
    op.drop_table("budget_events")
    op.drop_index("idx_provider_usage_reference", table_name="provider_usage")
    op.drop_index("idx_provider_usage_created", table_name="provider_usage")
    op.drop_table("provider_usage")
    op.drop_index("idx_metric_snapshots_project_captured", table_name="project_metric_snapshots")
    op.drop_table("project_metric_snapshots")
    op.drop_index("idx_project_sources_project_discovered", table_name="project_sources")
    op.drop_table("project_sources")
    op.drop_index("idx_system_jobs_status_created", table_name="system_jobs")
    op.drop_index("idx_system_jobs_lease", table_name="system_jobs")
    op.drop_table("system_jobs")
    op.drop_index("idx_projects_owner_status", table_name="projects")
    op.drop_index("idx_projects_canonical_url", table_name="projects")
    op.drop_table("projects")
    op.drop_table("users")

