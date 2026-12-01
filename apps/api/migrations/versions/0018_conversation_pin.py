"""Add conversations.is_pinned (pin important chats to the top)."""

import sqlalchemy as sa
from alembic import op

revision = "0018_conversation_pin"
down_revision = "0017_customer_staff_features"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )


def downgrade() -> None:
    op.drop_column("conversations", "is_pinned")
