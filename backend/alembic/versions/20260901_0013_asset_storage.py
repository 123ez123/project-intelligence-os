"""Generated asset permanent storage evidence

Revision ID: 20260901_0013
Revises: 20260901_0012
Create Date: 2026-09-01
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260901_0013"
down_revision: str | None = "20260901_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "generated_assets",
        sa.Column("storage_attempt_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("generated_assets", sa.Column("storage_error_code", sa.String(length=120)))
    op.add_column("generated_assets", sa.Column("storage_error_message", sa.Text()))
    op.add_column(
        "generated_assets",
        sa.Column("storage_lease_expires_at", sa.DateTime(timezone=True)),
    )
    op.add_column("generated_assets", sa.Column("content_sha256", sa.String(length=64)))
    op.add_column("generated_assets", sa.Column("content_type", sa.String(length=120)))
    op.add_column("generated_assets", sa.Column("size_bytes", sa.Integer()))
    # 保留数据库侧默认值。这样旧代码或运维脚本漏传该字段时仍安全地从 0 开始，
    # 同时避免 SQLite 不支持 `ALTER COLUMN ... DROP DEFAULT` 导致本地迁移失败。


def downgrade() -> None:
    op.drop_column("generated_assets", "size_bytes")
    op.drop_column("generated_assets", "content_type")
    op.drop_column("generated_assets", "content_sha256")
    op.drop_column("generated_assets", "storage_lease_expires_at")
    op.drop_column("generated_assets", "storage_error_message")
    op.drop_column("generated_assets", "storage_error_code")
    op.drop_column("generated_assets", "storage_attempt_count")
