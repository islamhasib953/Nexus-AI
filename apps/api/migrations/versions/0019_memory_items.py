"""Long-term memory items and rolling conversation summaries."""

import sqlalchemy as sa
from alembic import op

revision = "0019_memory_items"
down_revision = "0018_conversation_pin"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    if op.get_context().as_sql:  # `alembic --sql` has no database to inspect: emit everything
        return set()
    return set(sa.inspect(op.get_bind()).get_table_names())


def _indexes(table: str) -> set[str]:
    if op.get_context().as_sql:
        return set()
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    # Idempotent on purpose: the API calls create_all() at startup, so on a database that ran new
    # code before this migration, these tables already exist. Create only what is missing.
    existing = _tables()
    if "conversation_summaries" not in existing:
        _create_summaries()
    if "memory_items" not in existing:
        _create_items()
    present = _indexes("memory_items")
    if "ix_memory_items_user_id" not in present:
        op.create_index("ix_memory_items_user_id", "memory_items", ["user_id"])
    if "ix_memory_items_user_live" not in present:
        op.create_index("ix_memory_items_user_live", "memory_items", ["user_id", "deleted_at"])


def _create_summaries() -> None:
    op.create_table(
        "conversation_summaries",
        sa.Column(
            "conversation_id",
            sa.String(36),
            sa.ForeignKey("conversations.id"),
            primary_key=True,
        ),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("covered_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("turns_covered", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def _create_items() -> None:
    op.create_table(
        "memory_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(80), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False, server_default="fact"),
        sa.Column("slot", sa.String(24), nullable=True),
        sa.Column("source_type", sa.String(16), nullable=False, server_default="chat"),
        sa.Column("source_ref", sa.String(80), nullable=True),
        sa.Column("embedding_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("embedder", sa.String(80), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    existing = _tables()
    if "memory_items" in existing:
        op.drop_table("memory_items")
    if "conversation_summaries" in existing:
        op.drop_table("conversation_summaries")
