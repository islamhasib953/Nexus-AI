"""approval policy rules, settings and approval execution results

Revision ID: 0015_approval_policy
Revises: 0014_shared_memory_search
"""

import sqlalchemy as sa
from alembic import op

revision = "0015_approval_policy"
down_revision = "0014_shared_memory_search"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "policy_rules",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=80), nullable=False),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("roles", sa.String(length=200), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("mode", sa.String(length=20), nullable=False),
        sa.Column("approver_roles", sa.String(length=200), nullable=False),
        sa.Column("allow_self_approval", sa.Boolean(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.String(length=80), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_policy_rules_organization_id", "policy_rules", ["organization_id"])
    op.create_index("ix_policy_rules_action", "policy_rules", ["action"])
    op.create_table(
        "policy_settings",
        sa.Column("organization_id", sa.String(length=80), nullable=False),
        sa.Column("key", sa.String(length=60), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("organization_id", "key"),
    )
    op.create_table(
        "approval_executions",
        sa.Column("approval_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("approval_id"),
    )


def downgrade() -> None:
    op.drop_table("approval_executions")
    op.drop_table("policy_settings")
    op.drop_index("ix_policy_rules_action", table_name="policy_rules")
    op.drop_index("ix_policy_rules_organization_id", table_name="policy_rules")
    op.drop_table("policy_rules")
