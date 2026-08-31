"""AI screening and research evidence

Revision ID: 20260831_0003
Revises: 20260831_0002
Create Date: 2026-08-31
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260831_0003"
down_revision: str | None = "20260831_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


screening_decision = sa.Enum(
    "IGNORE",
    "WATCH",
    "RESEARCH",
    "DEEP_ANALYZE",
    name="screening_decision",
    native_enum=False,
)
research_evidence_type = sa.Enum(
    "OFFICIAL_CLAIM",
    "EXTERNAL_EVIDENCE",
    "SYSTEM_INFERENCE",
    "TEST_EVIDENCE",
    name="research_evidence_type",
    native_enum=False,
)


def upgrade() -> None:
    op.create_table(
        "project_screenings",
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("prompt_version", sa.String(length=80), nullable=False),
        sa.Column("provider", sa.String(length=120), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=True),
        sa.Column("is_relevant", sa.Boolean(), nullable=False),
        sa.Column("categories", sa.JSON(), nullable=False),
        sa.Column("novelty_score", sa.Integer(), nullable=False),
        sa.Column("practicality_score", sa.Integer(), nullable=False),
        sa.Column("trend_score", sa.Integer(), nullable=False),
        sa.Column("personal_relevance_score", sa.Integer(), nullable=False),
        sa.Column("content_potential_score", sa.Integer(), nullable=False),
        sa.Column("test_worthiness_score", sa.Integer(), nullable=False),
        sa.Column("decision", screening_decision, nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("raw_output", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["system_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", name="uq_project_screenings_job"),
    )
    op.create_index(
        "idx_project_screenings_project_created",
        "project_screenings",
        ["project_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "research_reports",
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("prompt_version", sa.String(length=80), nullable=False),
        sa.Column("provider", sa.String(length=120), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=True),
        sa.Column("executive_summary", sa.Text(), nullable=False),
        sa.Column("test_recommendation", sa.Text(), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["system_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", name="uq_research_reports_job"),
    )
    op.create_index(
        "idx_research_reports_project_created",
        "research_reports",
        ["project_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "research_evidence",
        sa.Column("report_id", sa.String(length=36), nullable=False),
        sa.Column("evidence_type", research_evidence_type, nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("source_key", sa.String(length=120), nullable=True),
        sa.Column("source_title", sa.String(length=500), nullable=True),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["research_reports.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_research_evidence_report_type",
        "research_evidence",
        ["report_id", "evidence_type"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_research_evidence_report_type", table_name="research_evidence")
    op.drop_table("research_evidence")
    op.drop_index("idx_research_reports_project_created", table_name="research_reports")
    op.drop_table("research_reports")
    op.drop_index("idx_project_screenings_project_created", table_name="project_screenings")
    op.drop_table("project_screenings")
