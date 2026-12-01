"""Add organization, user, and conversation visibility to RAG documents."""

import sqlalchemy as sa
from alembic import op

revision = "0011_document_visibility_scopes"
down_revision = "0010_release_gate_schema_alignment"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("scope", sa.String(length=20), nullable=False, server_default="organization"),
    )
    op.add_column("documents", sa.Column("conversation_id", sa.String(length=36), nullable=True))
    op.add_column(
        "documents",
        sa.Column("external_access", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_documents_scope", "documents", ["scope"])
    op.create_index("ix_documents_conversation_id", "documents", ["conversation_id"])
    op.create_index("ix_documents_external_access", "documents", ["external_access"])
    op.add_column(
        "document_chunks",
        sa.Column("owner_id", sa.String(length=80), nullable=False, server_default="legacy-owner"),
    )
    op.add_column(
        "document_chunks",
        sa.Column("scope", sa.String(length=20), nullable=False, server_default="organization"),
    )
    op.add_column(
        "document_chunks", sa.Column("conversation_id", sa.String(length=36), nullable=True)
    )
    op.add_column(
        "document_chunks",
        sa.Column("external_access", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_document_chunks_owner_id", "document_chunks", ["owner_id"])
    op.create_index("ix_document_chunks_scope", "document_chunks", ["scope"])
    op.create_index("ix_document_chunks_conversation_id", "document_chunks", ["conversation_id"])
    op.create_index("ix_document_chunks_external_access", "document_chunks", ["external_access"])


def downgrade() -> None:
    for name, table in (
        ("ix_document_chunks_external_access", "document_chunks"),
        ("ix_document_chunks_conversation_id", "document_chunks"),
        ("ix_document_chunks_scope", "document_chunks"),
        ("ix_document_chunks_owner_id", "document_chunks"),
        ("ix_documents_external_access", "documents"),
        ("ix_documents_conversation_id", "documents"),
        ("ix_documents_scope", "documents"),
    ):
        op.drop_index(name, table_name=table)
    for column, table in (
        ("external_access", "document_chunks"),
        ("conversation_id", "document_chunks"),
        ("scope", "document_chunks"),
        ("owner_id", "document_chunks"),
        ("external_access", "documents"),
        ("conversation_id", "documents"),
        ("scope", "documents"),
    ):
        op.drop_column(table, column)
