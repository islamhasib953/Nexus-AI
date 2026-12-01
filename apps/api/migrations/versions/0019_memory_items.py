"""Long-term memory items and rolling conversation summaries."""

import sqlalchemy as sa
from alembic import op

revision = "0019_memory_items"
down_revision = "0018_conversation_pin"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversation_summaries",
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id"), primary_key=True),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("covered_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("turns_covered", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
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
    op.create_index("ix_memory_items_user_id", "memory_items", ["user_id"])
    op.create_index("ix_memory_items_user_live", "memory_items", ["user_id", "deleted_at"])


def downgrade() -> None:
    op.drop_table("memory_items")
    op.drop_table("conversation_summaries")
