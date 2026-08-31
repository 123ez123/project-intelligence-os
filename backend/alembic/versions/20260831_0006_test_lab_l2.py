"""Test Lab L2 runtime evidence and claim verification

Revision ID: 20260831_0006
Revises: 20260831_0005
Create Date: 2026-08-31
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260831_0006"
down_revision: str | None = "20260831_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


test_evidence_type = sa.Enum(
    "LOG", "SCREENSHOT", "METRIC", "REPORT",
    name="test_evidence_type", native_enum=False,
)
claim_verification_status = sa.Enum(
    "VERIFIED", "PARTIALLY_VERIFIED", "NOT_VERIFIED", "FAILED", "NOT_TESTED",
    name="claim_verification_status", native_enum=False,
)


def upgrade() -> None:
    # batch mode 让同一份迁移能在 SQLite 验证，也能在 PostgreSQL 使用。
    with op.batch_alter_table("test_runs") as batch_op:
        batch_op.add_column(sa.Column("parent_test_run_id", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column("runtime_report", sa.JSON(), nullable=False, server_default="{}")
        )
        batch_op.add_column(sa.Column("score", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_test_runs_parent", "test_runs",
            ["parent_test_run_id"], ["id"], ondelete="SET NULL",
        )

    op.create_table(
        "test_evidence",
        sa.Column("test_run_id", sa.String(length=36), nullable=False),
        sa.Column("evidence_key", sa.String(length=160), nullable=False),
        sa.Column("evidence_type", test_evidence_type, nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("storage_uri", sa.String(length=2048), nullable=True),
        sa.Column("content_text", sa.Text(), nullable=True),
        sa.Column("content_sha256", sa.String(length=64), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["test_run_id"], ["test_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("test_run_id", "evidence_key", name="uq_test_evidence_run_key"),
    )
    op.create_index("idx_test_evidence_run_type", "test_evidence", ["test_run_id", "evidence_type"])

    op.create_table(
        "claim_verifications",
        sa.Column("test_run_id", sa.String(length=36), nullable=False),
        sa.Column("claim_key", sa.String(length=64), nullable=False),
        sa.Column("claim", sa.Text(), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column("status", claim_verification_status, nullable=False),
        sa.Column("evidence_id", sa.String(length=36), nullable=True),
        sa.Column("result", sa.Text(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["evidence_id"], ["test_evidence.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["test_run_id"], ["test_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("test_run_id", "claim_key", name="uq_claim_verifications_run_key"),
    )
    op.create_index(
        "idx_claim_verifications_run_status", "claim_verifications", ["test_run_id", "status"]
    )


def downgrade() -> None:
    op.drop_index("idx_claim_verifications_run_status", table_name="claim_verifications")
    op.drop_table("claim_verifications")
    op.drop_index("idx_test_evidence_run_type", table_name="test_evidence")
    op.drop_table("test_evidence")
    with op.batch_alter_table("test_runs") as batch_op:
        batch_op.drop_constraint("fk_test_runs_parent", type_="foreignkey")
        batch_op.drop_column("score")
        batch_op.drop_column("runtime_report")
        batch_op.drop_column("parent_test_run_id")
