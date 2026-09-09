"""create payment webhook events

Revision ID: b5d9c4e1a7f2
Revises: f4d1a72c9e35
Create Date: 2026-09-04 09:00:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "b5d9c4e1a7f2"
down_revision: str | None = "f4d1a72c9e35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


payment_webhook_event_status = postgresql.ENUM(
    "received",
    "processed",
    "manual_review",
    name="payment_webhook_event_status",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    payment_webhook_event_status.create(bind, checkfirst=True)

    op.create_table(
        "payment_webhook_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("provider_payment_id", sa.String(length=256), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("expected_payment_id", sa.Uuid(), nullable=True),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("provider_paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            payment_webhook_event_status,
            server_default=sa.text("'received'"),
            nullable=False,
        ),
        sa.Column("review_reason", sa.String(length=128), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "length(provider) > 0",
            name="payment_webhook_event_provider_not_empty",
        ),
        sa.CheckConstraint(
            "length(provider_payment_id) > 0",
            name="payment_webhook_event_provider_payment_id_not_empty",
        ),
        sa.CheckConstraint(
            "amount > 0",
            name="payment_webhook_event_amount_positive",
        ),
        sa.CheckConstraint(
            "length(currency) = 3",
            name="payment_webhook_event_currency_length",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "provider_payment_id",
            "event_type",
            name="payment_webhook_event_provider_delivery_unique",
        ),
    )
    op.create_index(
        "ix_payment_webhook_events_order_id",
        "payment_webhook_events",
        ["order_id"],
        unique=False,
    )
    op.create_index(
        "ix_payment_webhook_events_payment_id",
        "payment_webhook_events",
        ["payment_id"],
        unique=False,
    )
    op.create_index(
        "ix_payment_webhook_events_status",
        "payment_webhook_events",
        ["status"],
        unique=False,
    )
    op.create_index(
        "payment_webhook_event_manual_review_index",
        "payment_webhook_events",
        ["status", "received_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "payment_webhook_event_manual_review_index",
        table_name="payment_webhook_events",
    )
    op.drop_index(
        "ix_payment_webhook_events_status", table_name="payment_webhook_events"
    )
    op.drop_index(
        "ix_payment_webhook_events_payment_id",
        table_name="payment_webhook_events",
    )
    op.drop_index(
        "ix_payment_webhook_events_order_id",
        table_name="payment_webhook_events",
    )
    op.drop_table("payment_webhook_events")

    bind = op.get_bind()
    payment_webhook_event_status.drop(bind, checkfirst=True)
