"""Content drafts and quality gate evidence

Revision ID: 20260831_0008
Revises: 20260831_0007
Create Date: 2026-08-31
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260831_0008"
down_revision: str | None = "20260831_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


channel = sa.Enum("X", "XIAOHONGSHU", name="content_channel", native_enum=False)
draft_status = sa.Enum("DRAFT", "READY", "PUBLISHED", name="content_draft_status", native_enum=False)
quality_status = sa.Enum("PASSED", "FAILED", name="content_quality_status", native_enum=False)
test_level = sa.Enum("L1", "L2", "L3", name="content_test_level", native_enum=False)
test_confidence = sa.Enum("A", "B", "C", "D", name="content_test_confidence", native_enum=False)


def upgrade() -> None:
    op.create_table(
        "content_drafts",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("research_report_id", sa.String(length=36), nullable=False),
        sa.Column("test_run_id", sa.String(length=36), nullable=False),
        sa.Column("channel", channel, nullable=False),
        sa.Column("status", draft_status, nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("original_title", sa.String(length=500), nullable=False),
        sa.Column("original_body", sa.Text(), nullable=False),
        sa.Column("revision_count", sa.Integer(), nullable=False),
        sa.Column("quality_status", quality_status, nullable=False),
        sa.Column("quality_report", sa.JSON(), nullable=False),
        sa.Column("evidence_snapshot", sa.JSON(), nullable=False),
        sa.Column("input_snapshot", sa.JSON(), nullable=False),
        sa.Column("persona_version", sa.Integer(), nullable=False),
        sa.Column("test_level", test_level, nullable=False),
        sa.Column("test_confidence", test_confidence, nullable=False),
        sa.Column("generation_prompt_version", sa.String(length=80), nullable=False),
        sa.Column("quality_prompt_version", sa.String(length=80), nullable=False),
        sa.Column("provider", sa.String(length=120), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["system_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["research_report_id"], ["research_reports.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["test_run_id"], ["test_runs.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", name="uq_content_drafts_job"),
    )
    op.create_index(
        "idx_content_drafts_owner_status_updated",
        "content_drafts", ["owner_id", "status", "updated_at"],
    )
    op.create_index(
        "idx_content_drafts_project_channel", "content_drafts", ["project_id", "channel"]
    )


def downgrade() -> None:
    op.drop_index("idx_content_drafts_project_channel", table_name="content_drafts")
    op.drop_index("idx_content_drafts_owner_status_updated", table_name="content_drafts")
    op.drop_table("content_drafts")
