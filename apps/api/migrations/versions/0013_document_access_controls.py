"""Add folder and explicit user allow-list controls to documents."""

import sqlalchemy as sa
from alembic import op

revision = "0013_document_access_controls"
down_revision = "0012_local_users"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("folder_path", sa.String(length=300), nullable=False, server_default="company"),
    )
    op.add_column(
        "documents",
        sa.Column("allowed_user_ids_json", sa.Text(), nullable=False, server_default="[]"),
    )
    op.create_index("ix_documents_folder_path", "documents", ["folder_path"])


def downgrade() -> None:
    op.drop_index("ix_documents_folder_path", table_name="documents")
    op.drop_column("documents", "allowed_user_ids_json")
    op.drop_column("documents", "folder_path")
