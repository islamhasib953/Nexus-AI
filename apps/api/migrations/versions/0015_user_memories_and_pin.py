"""Add user memories table and conversation is_pinned flag."""

import sqlalchemy as sa
from alembic import op

revision = "0015_user_memories_and_pin"
down_revision = "0014_teams_and_document_teams"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    op.create_table(
        "user_memories",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(80), nullable=False),
        sa.Column("user_id", sa.String(80), nullable=False),
        sa.Column("key", sa.String(80), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("source_conversation_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "user_id", "key", name="ux_user_memory_key"),
    )
    op.create_index(
        "ix_user_memories_org_user", "user_memories", ["organization_id", "user_id"]
    )
    op.create_index(
        "ix_user_memories_organization_id", "user_memories", ["organization_id"]
    )
    op.create_index("ix_user_memories_user_id", "user_memories", ["user_id"])
    op.create_index("ix_user_memories_key", "user_memories", ["key"])


def downgrade() -> None:
    op.drop_index("ix_user_memories_key", table_name="user_memories")
    op.drop_index("ix_user_memories_user_id", table_name="user_memories")
    op.drop_index("ix_user_memories_organization_id", table_name="user_memories")
    op.drop_index("ix_user_memories_org_user", table_name="user_memories")
    op.drop_table("user_memories")
    op.drop_column("conversations", "is_pinned")
