"""message meta (tool results and citations)

Revision ID: 0011_message_meta
Revises: 0010_accounts_retail_scope
"""

import sqlalchemy as sa
from alembic import op

revision = "0011_message_meta"
down_revision = "0010_accounts_retail_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("meta", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "meta")
