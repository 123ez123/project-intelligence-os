"""Persona workspace, voice, rules, examples and suggestions

Revision ID: 20260831_0007
Revises: 20260831_0006
Create Date: 2026-08-31
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260831_0007"
down_revision: str | None = "20260831_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


example_type = sa.Enum(
    "SATISFIED", "USER_FINAL", "PERFORMING", "AI_ORIGINAL", "NEGATIVE",
    name="persona_example_type", native_enum=False,
)
suggestion_target = sa.Enum(
    "PERSONA", "VOICE", "CONTENT_RULE",
    name="persona_suggestion_target", native_enum=False,
)
suggestion_status = sa.Enum(
    "PENDING", "ACCEPTED", "REJECTED",
    name="persona_suggestion_status", native_enum=False,
)


def upgrade() -> None:
    op.create_table(
        "persona_profiles",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("long_term_persona", sa.JSON(), nullable=False),
        sa.Column("style_memory", sa.JSON(), nullable=False),
        sa.Column("recent_taste", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", name="uq_persona_profiles_owner"),
    )
    op.create_table(
        "voice_preferences",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("preference_key", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "preference_key", name="uq_voice_preferences_owner_key"),
    )
    op.create_index(
        "idx_voice_preferences_owner_category", "voice_preferences", ["owner_id", "category"]
    )
    op.create_table(
        "content_rules",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("rule_key", sa.String(length=120), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("is_hard_rule", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "rule_key", name="uq_content_rules_owner_key"),
    )
    op.create_index("idx_content_rules_owner_order", "content_rules", ["owner_id", "sort_order"])
    op.create_table(
        "persona_examples",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("example_type", example_type, nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("topics", sa.JSON(), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_persona_examples_owner_type_created",
        "persona_examples", ["owner_id", "example_type", "created_at"],
    )
    op.create_table(
        "persona_suggestions",
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("target", suggestion_target, nullable=False),
        sa.Column("target_key", sa.String(length=120), nullable=False),
        sa.Column("proposed_value", sa.JSON(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence_refs", sa.JSON(), nullable=False),
        sa.Column("evidence_count", sa.Integer(), nullable=False),
        sa.Column("status", suggestion_status, nullable=False),
        sa.Column("resolved_value", sa.JSON(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_persona_suggestions_owner_status_created",
        "persona_suggestions", ["owner_id", "status", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("idx_persona_suggestions_owner_status_created", table_name="persona_suggestions")
    op.drop_table("persona_suggestions")
    op.drop_index("idx_persona_examples_owner_type_created", table_name="persona_examples")
    op.drop_table("persona_examples")
    op.drop_index("idx_content_rules_owner_order", table_name="content_rules")
    op.drop_table("content_rules")
    op.drop_index("idx_voice_preferences_owner_category", table_name="voice_preferences")
    op.drop_table("voice_preferences")
    op.drop_table("persona_profiles")
