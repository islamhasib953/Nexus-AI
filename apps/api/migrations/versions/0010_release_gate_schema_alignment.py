"""Align release-gate indexes with ORM metadata."""

from alembic import op

revision = "0010_release_gate_schema_alignment"
down_revision = "0009_tenant_scoped_tool_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    indexes = {
        "ix_conversations_org_owner_updated": (
            "conversations",
            ["organization_id", "owner_id", "updated_at"],
        ),
        "ix_conversations_organization_id": ("conversations", ["organization_id"]),
        "ix_conversations_owner_id": ("conversations", ["owner_id"]),
        "ix_messages_conversation_id": ("messages", ["conversation_id"]),
        "ix_messages_run_id": ("messages", ["run_id"]),
        "ix_model_usage_organization_id": ("model_usage", ["organization_id"]),
        "ix_run_events_run_id": ("run_events", ["run_id"]),
        "ix_runs_conversation_id": ("runs", ["conversation_id"]),
        "ix_runs_organization_id": ("runs", ["organization_id"]),
        "ix_runs_requester_id": ("runs", ["requester_id"]),
        "ix_runs_status": ("runs", ["status"]),
    }
    for name, (table, columns) in indexes.items():
        op.create_index(name, table, columns)
    op.drop_index("ix_response_cache_cache_key", table_name="response_cache")
    op.create_index("ix_response_cache_cache_key", "response_cache", ["cache_key"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_response_cache_cache_key", table_name="response_cache")
    op.create_index("ix_response_cache_cache_key", "response_cache", ["cache_key"])
    for name, table in {
        "ix_conversations_org_owner_updated": "conversations",
        "ix_conversations_organization_id": "conversations",
        "ix_conversations_owner_id": "conversations",
        "ix_messages_conversation_id": "messages",
        "ix_messages_run_id": "messages",
        "ix_model_usage_organization_id": "model_usage",
        "ix_run_events_run_id": "run_events",
        "ix_runs_conversation_id": "runs",
        "ix_runs_organization_id": "runs",
        "ix_runs_requester_id": "runs",
        "ix_runs_status": "runs",
    }.items():
        op.drop_index(name, table_name=table)
