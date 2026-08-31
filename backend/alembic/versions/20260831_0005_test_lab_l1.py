"""Test Lab L1 static verification and security findings

Revision ID: 20260831_0005
Revises: 20260831_0004
Create Date: 2026-08-31
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260831_0005"
down_revision: str | None = "20260831_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


test_level = sa.Enum("L1", "L2", "L3", name="test_level", native_enum=False)
test_run_status = sa.Enum(
    "QUEUED", "RUNNING", "WAITING_APPROVAL", "SUCCEEDED", "FAILED", "CANCELLED",
    name="test_run_status", native_enum=False,
)
test_confidence = sa.Enum("A", "B", "C", "D", name="test_confidence", native_enum=False)
security_decision = sa.Enum(
    "ELIGIBLE_FOR_L2", "APPROVAL_REQUIRED", "BLOCKED", "INSUFFICIENT_EVIDENCE",
    name="security_decision", native_enum=False,
)
finding_severity = sa.Enum(
    "INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL",
    name="finding_severity", native_enum=False,
)
policy_action = sa.Enum(
    "REVIEW", "APPROVAL_REQUIRED", "BLOCK",
    name="policy_action", native_enum=False,
)


def upgrade() -> None:
    op.create_table(
        "test_runs",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("test_level", test_level, nullable=False),
        sa.Column("status", test_run_status, nullable=False),
        sa.Column("confidence", test_confidence, nullable=False),
        sa.Column("security_decision", security_decision, nullable=True),
        sa.Column("policy_version", sa.String(length=80), nullable=False),
        sa.Column("source_ref", sa.String(length=255), nullable=True),
        sa.Column("source_commit_sha", sa.String(length=80), nullable=True),
        sa.Column("environment", sa.JSON(), nullable=False),
        sa.Column("static_report", sa.JSON(), nullable=False),
        sa.Column("safety_score", sa.Integer(), nullable=True),
        sa.Column("conclusion", sa.Text(), nullable=True),
        sa.Column("requires_approval", sa.Boolean(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["system_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", name="uq_test_runs_job"),
    )
    op.create_index(
        "idx_test_runs_owner_status_created", "test_runs", ["owner_id", "status", "created_at"]
    )
    op.create_index(
        "idx_test_runs_project_created", "test_runs", ["project_id", "created_at"]
    )

    op.create_table(
        "test_artifacts",
        sa.Column("test_run_id", sa.String(length=36), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("path", sa.String(length=1000), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=False),
        sa.Column("object_sha", sa.String(length=80), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("inspected", sa.Boolean(), nullable=False),
        sa.Column("content_truncated", sa.Boolean(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["test_run_id"], ["test_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("test_run_id", "path", name="uq_test_artifacts_run_path"),
    )
    op.create_index(
        "idx_test_artifacts_run_category", "test_artifacts", ["test_run_id", "category"]
    )

    op.create_table(
        "security_findings",
        sa.Column("test_run_id", sa.String(length=36), nullable=False),
        sa.Column("code", sa.String(length=120), nullable=False),
        sa.Column("severity", finding_severity, nullable=False),
        sa.Column("policy_action", policy_action, nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("source_path", sa.String(length=1000), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("evidence_excerpt", sa.Text(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["test_run_id"], ["test_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "test_run_id", "code", "source_path", "line_number",
            name="uq_security_findings_run_location",
        ),
    )
    op.create_index(
        "idx_security_findings_run_severity", "security_findings", ["test_run_id", "severity"]
    )


def downgrade() -> None:
    op.drop_index("idx_security_findings_run_severity", table_name="security_findings")
    op.drop_table("security_findings")
    op.drop_index("idx_test_artifacts_run_category", table_name="test_artifacts")
    op.drop_table("test_artifacts")
    op.drop_index("idx_test_runs_project_created", table_name="test_runs")
    op.drop_index("idx_test_runs_owner_status_created", table_name="test_runs")
    op.drop_table("test_runs")
