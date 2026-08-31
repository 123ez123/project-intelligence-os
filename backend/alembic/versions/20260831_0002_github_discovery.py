"""GitHub discovery candidates and normalized repository metadata

Revision ID: 20260831_0002
Revises: 20260831_0001
Create Date: 2026-08-31
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260831_0002"
down_revision: str | None = "20260831_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


candidate_source_type = sa.Enum(
    "GITHUB",
    "HACKER_NEWS",
    "REDDIT",
    "MANUAL_URL",
    name="candidate_source_type",
    native_enum=False,
)
candidate_status = sa.Enum(
    "DISCOVERED",
    "FILTERED",
    "ACCEPTED",
    "PERSISTED",
    "FAILED",
    name="candidate_status",
    native_enum=False,
)


def upgrade() -> None:
    op.add_column("projects", sa.Column("primary_language", sa.String(length=100), nullable=True))
    op.add_column("projects", sa.Column("license_spdx", sa.String(length=100), nullable=True))
    op.add_column("projects", sa.Column("topics", sa.JSON(), server_default="[]", nullable=False))
    op.add_column("projects", sa.Column("repository_created_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("projects", sa.Column("repository_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("projects", sa.Column("last_commit_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("projects", sa.Column("latest_release", sa.JSON(), nullable=True))

    op.add_column(
        "project_sources",
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.add_column(
        "project_sources", sa.Column("mention_count", sa.Integer(), server_default="1", nullable=False)
    )
    # batch mode 同时兼容 PostgreSQL 和本地 SQLite 迁移验证。
    with op.batch_alter_table("project_metric_snapshots") as batch_op:
        batch_op.add_column(sa.Column("collection_job_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            "fk_metric_snapshots_collection_job",
            "system_jobs",
            ["collection_job_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_unique_constraint(
            "uq_metric_snapshots_project_collection_job",
            ["project_id", "collection_job_id"],
        )

    op.create_table(
        "discovery_candidates",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=True),
        sa.Column("source", candidate_source_type, nullable=False),
        sa.Column("source_external_id", sa.String(length=500), nullable=False),
        sa.Column("canonical_url", sa.String(length=2048), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("author", sa.String(length=500), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", candidate_status, nullable=False),
        sa.Column("filter_reasons", sa.JSON(), nullable=False),
        sa.Column("filter_version", sa.String(length=80), nullable=True),
        sa.Column("filter_detail", sa.JSON(), nullable=False),
        sa.Column("raw_metadata", sa.JSON(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "owner_id", "source", "source_external_id", name="uq_candidates_owner_source_external_id"
        ),
    )
    op.create_index(
        "idx_candidates_owner_status_discovered",
        "discovery_candidates",
        ["owner_id", "status", "discovered_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_candidates_owner_status_discovered", table_name="discovery_candidates")
    op.drop_table("discovery_candidates")
    with op.batch_alter_table("project_metric_snapshots") as batch_op:
        batch_op.drop_constraint(
            "uq_metric_snapshots_project_collection_job",
            type_="unique",
        )
        batch_op.drop_constraint(
            "fk_metric_snapshots_collection_job",
            type_="foreignkey",
        )
        batch_op.drop_column("collection_job_id")
    op.drop_column("project_sources", "mention_count")
    op.drop_column("project_sources", "last_seen_at")
    op.drop_column("projects", "latest_release")
    op.drop_column("projects", "last_commit_at")
    op.drop_column("projects", "repository_updated_at")
    op.drop_column("projects", "repository_created_at")
    op.drop_column("projects", "topics")
    op.drop_column("projects", "license_spdx")
    op.drop_column("projects", "primary_language")
