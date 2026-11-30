"""agent settings and notification state

Revision ID: 0016_admin_settings
Revises: 0015_approval_policy
"""

import sqlalchemy as sa
from alembic import op

revision = "0016_admin_settings"
down_revision = "0015_approval_policy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_settings",
        sa.Column("organization_id", sa.String(length=80), nullable=False),
        sa.Column("agent_role", sa.String(length=60), nullable=False),
        sa.Column("model_id", sa.String(length=160), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("temperature", sa.Float(), nullable=True),
        sa.Column("max_tokens", sa.Integer(), nullable=True),
        sa.Column("updated_by", sa.String(length=80), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("organization_id", "agent_role"),
    )
    op.create_table(
        "notification_prefs",
        sa.Column("organization_id", sa.String(length=80), nullable=False),
        sa.Column("email_enabled", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("organization_id"),
    )
    op.create_table(
        "notification_reads",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "key"),
    )


def downgrade() -> None:
    op.drop_table("notification_reads")
    op.drop_table("notification_prefs")
    op.drop_table("agent_settings")
