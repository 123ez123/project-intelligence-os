"""Telegram remote, digest, and outbox

Revision ID: 20260831_0004
Revises: 20260831_0003
Create Date: 2026-08-31
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260831_0004"
down_revision: str | None = "20260831_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


update_status = sa.Enum(
    "RECEIVED", "PROCESSED", "REJECTED", "FAILED",
    name="telegram_update_status", native_enum=False,
)
outbox_status = sa.Enum(
    "PENDING", "SENT", "FAILED",
    name="telegram_outbox_status", native_enum=False,
)


def upgrade() -> None:
    op.create_table(
        "telegram_updates",
        sa.Column("update_id", sa.BigInteger(), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("chat_id", sa.String(length=120), nullable=False),
        sa.Column("sender_id", sa.String(length=120), nullable=True),
        sa.Column("message_text", sa.Text(), nullable=True),
        sa.Column("status", update_status, nullable=False),
        sa.Column("intent", sa.String(length=80), nullable=True),
        sa.Column("raw_payload", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("update_id", name="uq_telegram_updates_update_id"),
    )
    op.create_index(
        "idx_telegram_updates_status_created",
        "telegram_updates",
        ["status", "created_at"],
        unique=False,
    )

    op.create_table(
        "telegram_outbox",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("update_record_id", sa.String(length=36), nullable=True),
        sa.Column("chat_id", sa.String(length=120), nullable=False),
        sa.Column("dedupe_key", sa.String(length=500), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("reply_markup", sa.JSON(), nullable=True),
        sa.Column("status", outbox_status, nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("provider_message_id", sa.String(length=120), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["update_record_id"], ["telegram_updates.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dedupe_key", name="uq_telegram_outbox_dedupe_key"),
    )
    op.create_index(
        "idx_telegram_outbox_status_created",
        "telegram_outbox",
        ["status", "created_at"],
        unique=False,
    )

    op.create_table(
        "telegram_digests",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("chat_id", sa.String(length=120), nullable=False),
        sa.Column("digest_date", sa.Date(), nullable=False),
        sa.Column("project_ids", sa.JSON(), nullable=False),
        sa.Column("digest_text", sa.Text(), nullable=False),
        sa.Column("outbox_id", sa.String(length=36), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["outbox_id"], ["telegram_outbox.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "owner_id", "chat_id", "digest_date",
            name="uq_telegram_digests_owner_chat_date",
        ),
    )
    op.create_index(
        "idx_telegram_digests_owner_date",
        "telegram_digests",
        ["owner_id", "digest_date"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_telegram_digests_owner_date", table_name="telegram_digests")
    op.drop_table("telegram_digests")
    op.drop_index("idx_telegram_outbox_status_created", table_name="telegram_outbox")
    op.drop_table("telegram_outbox")
    op.drop_index("idx_telegram_updates_status_created", table_name="telegram_updates")
    op.drop_table("telegram_updates")
