"""saved addresses, preferences, quotes, ticket triage, shipment exception log

Revision ID: 0016_customer_staff_features
Revises: 0015_approval_policy
"""

import sqlalchemy as sa
from alembic import op

revision = "0016_customer_staff_features"
down_revision = "0015_approval_policy"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "saved_addresses",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("customer_id", sa.String(36), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("label", sa.String(40), nullable=False),
        sa.Column("recipient", sa.String(160), nullable=False),
        sa.Column("line1", sa.String(200), nullable=False),
        sa.Column("line2", sa.String(200), nullable=False),
        sa.Column("city", sa.String(80), nullable=False),
        sa.Column("governorate", sa.String(80), nullable=False),
        sa.Column("postal_code", sa.String(20), nullable=False),
        sa.Column("phone", sa.String(40), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index("ix_saved_addresses_customer_id", "saved_addresses", ["customer_id"])
    op.create_table(
        "customer_preferences",
        sa.Column("customer_id", sa.String(36), sa.ForeignKey("customers.id"), primary_key=True),
        sa.Column("language", sa.String(8), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("contact_channel", sa.String(12), nullable=False),
        sa.Column("delivery_window", sa.String(16), nullable=False),
        sa.Column("notify_orders", sa.Boolean(), nullable=False),
        sa.Column("marketing", sa.Boolean(), nullable=False),
        sa.Column("updated_at", TS, nullable=False),
    )
    op.create_table(
        "quotes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("number", sa.String(24), nullable=False),
        sa.Column("customer_id", sa.String(36), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("created_by", sa.String(80), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("lines_json", sa.Text(), nullable=False),
        sa.Column("subtotal", sa.Float(), nullable=False),
        sa.Column("discount_pct", sa.Float(), nullable=False),
        sa.Column("total", sa.Float(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("valid_until", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("sent_at", TS, nullable=True),
    )
    op.create_index("ix_quotes_number", "quotes", ["number"], unique=True)
    op.create_index("ix_quotes_customer_id", "quotes", ["customer_id"])
    op.create_index("ix_quotes_status", "quotes", ["status"])
    op.create_table(
        "ticket_meta",
        sa.Column("issue_id", sa.String(36), sa.ForeignKey("order_issues.id"), primary_key=True),
        sa.Column("priority", sa.String(10), nullable=False),
        sa.Column("assignee_id", sa.String(80), nullable=True),
        sa.Column("first_response_at", TS, nullable=True),
        sa.Column("updated_at", TS, nullable=False),
    )
    op.create_table(
        "shipment_exception_log",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("shipment_id", sa.String(36), sa.ForeignKey("shipments.id"), nullable=False),
        sa.Column("resolution", sa.String(24), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.String(80), nullable=False),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index(
        "ix_shipment_exception_log_shipment_id", "shipment_exception_log", ["shipment_id"]
    )


def downgrade() -> None:
    for table in (
        "shipment_exception_log",
        "ticket_meta",
        "quotes",
        "customer_preferences",
        "saved_addresses",
    ):
        op.drop_table(table)
