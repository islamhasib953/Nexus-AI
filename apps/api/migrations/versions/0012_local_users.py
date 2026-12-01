"""Add local users for JWT identity and administrator management."""

import sqlalchemy as sa
from alembic import op

revision = "0012_local_users"
down_revision = "0011_document_visibility_scopes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(80), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("display_name", sa.String(160), nullable=False),
        sa.Column("password_hash", sa.String(256), nullable=False),
        sa.Column("role", sa.String(32), nullable=False, server_default="external_customer"),
        sa.Column("workspace", sa.String(20), nullable=False, server_default="customer"),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_organization_id", "users", ["organization_id"])
    op.create_index("ix_users_role", "users", ["role"])
    op.create_index("ix_users_workspace", "users", ["workspace"])
    op.create_index("ix_users_status", "users", ["status"])


def downgrade() -> None:
    for name in (
        "ix_users_status",
        "ix_users_workspace",
        "ix_users_role",
        "ix_users_organization_id",
        "ix_users_email",
    ):
        op.drop_index(name, table_name="users")
    op.drop_table("users")
