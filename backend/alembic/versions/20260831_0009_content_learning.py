"""Append-only content versions and persona learning events

Revision ID: 20260831_0009
Revises: 20260831_0008
Create Date: 2026-08-31
"""

from collections.abc import Sequence
import hashlib
import uuid

from alembic import context
from alembic import op
import sqlalchemy as sa


revision: str = "20260831_0009"
down_revision: str | None = "20260831_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


version_kind = sa.Enum(
    "AI_ORIGINAL",
    "AI_REVISED",
    "USER_EDIT",
    name="content_version_kind",
    native_enum=False,
)
learning_event_type = sa.Enum(
    "CONTENT_EDIT",
    name="persona_learning_event_type",
    native_enum=False,
)


def upgrade() -> None:
    # 旧草稿会在本次在线迁移中回填；新草稿由领域服务在生成事务内建立基线。
    op.add_column(
        "content_drafts",
        sa.Column("current_version_number", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "content_drafts",
        sa.Column("quality_checked_version_number", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column("content_drafts", sa.Column("ready_version_number", sa.Integer(), nullable=True))

    op.create_table(
        "content_versions",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("draft_id", sa.String(length=36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("kind", version_kind, nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("parent_version_id", sa.String(length=36), nullable=True),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version_number > 0", name="ck_content_versions_positive_number"),
        sa.ForeignKeyConstraint(["draft_id"], ["content_drafts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["parent_version_id"], ["content_versions.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "draft_id", "version_number", name="uq_content_versions_draft_number"
        ),
        sa.UniqueConstraint(
            "owner_id", "idempotency_key", name="uq_content_versions_owner_idempotency"
        ),
    )
    op.create_index(
        "idx_content_versions_draft_created",
        "content_versions",
        ["draft_id", "created_at"],
    )

    if not context.is_offline_mode():
        _backfill_existing_drafts()

    op.create_table(
        "persona_learning_events",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("draft_id", sa.String(length=36), nullable=False),
        sa.Column("from_version_id", sa.String(length=36), nullable=False),
        sa.Column("to_version_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", learning_event_type, nullable=False),
        sa.Column("diff_data", sa.JSON(), nullable=False),
        sa.Column("signal_keys", sa.JSON(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["draft_id"], ["content_drafts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["from_version_id"], ["content_versions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["to_version_id"], ["content_versions.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "owner_id", "idempotency_key", name="uq_learning_events_owner_idempotency"
        ),
        sa.UniqueConstraint("to_version_id", name="uq_learning_events_to_version"),
    )
    op.create_index(
        "idx_learning_events_owner_created",
        "persona_learning_events",
        ["owner_id", "created_at"],
    )
    op.create_index(
        "idx_learning_events_draft_created",
        "persona_learning_events",
        ["draft_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("idx_learning_events_draft_created", table_name="persona_learning_events")
    op.drop_index("idx_learning_events_owner_created", table_name="persona_learning_events")
    op.drop_table("persona_learning_events")
    op.drop_index("idx_content_versions_draft_created", table_name="content_versions")
    op.drop_table("content_versions")
    op.drop_column("content_drafts", "ready_version_number")
    op.drop_column("content_drafts", "quality_checked_version_number")
    op.drop_column("content_drafts", "current_version_number")


def _content_hash(title: str, body: str) -> str:
    return hashlib.sha256(f"{title}\0{body}".encode("utf-8")).hexdigest()


def _backfill_existing_drafts() -> None:
    """把 Phase 7 已有草稿转为不可变基线。

    Alembic 的离线 SQL 模式无法读取现有行，因此只生成结构 DDL；
    真正执行升级（SQLite/PostgreSQL 在线模式）会逐行完成该回填。
    """

    bind = op.get_bind()
    drafts = sa.table(
        "content_drafts",
        sa.column("id", sa.String),
        sa.column("owner_id", sa.String),
        sa.column("status", sa.String),
        sa.column("title", sa.Text),
        sa.column("body", sa.Text),
        sa.column("original_title", sa.Text),
        sa.column("original_body", sa.Text),
        sa.column("revision_count", sa.Integer),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("current_version_number", sa.Integer),
        sa.column("quality_checked_version_number", sa.Integer),
        sa.column("ready_version_number", sa.Integer),
    )
    versions = sa.table(
        "content_versions",
        sa.column("owner_id", sa.String),
        sa.column("draft_id", sa.String),
        sa.column("version_number", sa.Integer),
        sa.column("kind", sa.String),
        sa.column("title", sa.Text),
        sa.column("body", sa.Text),
        sa.column("parent_version_id", sa.String),
        sa.column("idempotency_key", sa.String),
        sa.column("content_hash", sa.String),
        sa.column("id", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    rows = bind.execute(sa.select(drafts)).mappings().all()
    for row in rows:
        original_id = str(uuid.uuid4())
        bind.execute(
            versions.insert().values(
                owner_id=row["owner_id"],
                draft_id=row["id"],
                version_number=1,
                kind="AI_ORIGINAL",
                title=row["original_title"],
                body=row["original_body"],
                parent_version_id=None,
                idempotency_key=f"bootstrap:{row['id']}:ai-original",
                content_hash=_content_hash(row["original_title"], row["original_body"]),
                id=original_id,
                created_at=row["created_at"],
            )
        )
        current_number = 1
        if (
            row["revision_count"] > 0
            or row["title"] != row["original_title"]
            or row["body"] != row["original_body"]
        ):
            bind.execute(
                versions.insert().values(
                    owner_id=row["owner_id"],
                    draft_id=row["id"],
                    version_number=2,
                    kind="AI_REVISED",
                    title=row["title"],
                    body=row["body"],
                    parent_version_id=original_id,
                    idempotency_key=f"bootstrap:{row['id']}:ai-revised",
                    content_hash=_content_hash(row["title"], row["body"]),
                    id=str(uuid.uuid4()),
                    created_at=row["created_at"],
                )
            )
            current_number = 2
        ready_number = current_number if row["status"] in {"READY", "PUBLISHED"} else None
        bind.execute(
            drafts.update()
            .where(drafts.c.id == row["id"])
            .values(
                current_version_number=current_number,
                quality_checked_version_number=current_number,
                ready_version_number=ready_number,
            )
        )
