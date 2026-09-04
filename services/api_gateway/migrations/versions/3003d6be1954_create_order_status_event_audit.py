"""create order status event audit

Revision ID: 3003d6be1954
Revises: 9254b0d06bcb
Create Date: 2026-09-04 09:29:25.086281

"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "3003d6be1954"
down_revision: str | None = "9254b0d06bcb"
branch_labels: str | None = None
depends_on: str | None = None

order_status = postgresql.ENUM(
    "pending_review",
    "awaiting_payment",
    "pending_payment",
    "awaiting_cash_confirmation",
    "paid",
    "confirmed",
    "fulfilled",
    "canceled",
    "expired",
    name="order_status",
    create_type=False,
)
delivery_status = postgresql.ENUM(
    "pending",
    "ready",
    "shipped",
    "delivered",
    "canceled",
    name="delivery_status",
    create_type=False,
)


def upgrade() -> None:
    op.create_table(
        "order_status_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", order_status, nullable=True),
        sa.Column("new_status", order_status, nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source IN ('checkout', 'admin', 'payment_provider', 'system')",
            name="order_status_event_source_is_known",
        ),
        sa.CheckConstraint(
            "previous_status IS NULL OR previous_status <> new_status",
            name="order_status_event_must_change_status",
        ),
        sa.CheckConstraint(
            "reason_code IS NULL OR length(reason_code) > 0",
            name="order_status_event_reason_code_not_empty",
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_order_status_events_actor_user_id"),
        "order_status_events",
        ["actor_user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_order_status_events_order_id"),
        "order_status_events",
        ["order_id"],
        unique=False,
    )
    op.create_index(
        "order_status_event_order_created_at_index",
        "order_status_events",
        ["order_id", "created_at", "id"],
        unique=False,
    )
    op.create_table(
        "delivery_status_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("delivery_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", delivery_status, nullable=True),
        sa.Column("new_status", delivery_status, nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column("tracking_number", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "previous_status IS NULL OR previous_status <> new_status "
            "OR reason_code = 'tracking_number_updated'",
            name="delivery_status_event_must_change_status",
        ),
        sa.CheckConstraint(
            "source IN ('checkout', 'admin', 'payment_provider', 'system')",
            name="delivery_status_event_source_is_known",
        ),
        sa.CheckConstraint(
            "reason_code IS NULL OR length(reason_code) > 0",
            name="delivery_status_event_reason_code_not_empty",
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["delivery_id"],
            ["deliveries.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "delivery_status_event_delivery_created_at_index",
        "delivery_status_events",
        ["delivery_id", "created_at", "id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_delivery_status_events_actor_user_id"),
        "delivery_status_events",
        ["actor_user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_delivery_status_events_delivery_id"),
        "delivery_status_events",
        ["delivery_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_delivery_status_events_delivery_id"),
        table_name="delivery_status_events",
    )
    op.drop_index(
        op.f("ix_delivery_status_events_actor_user_id"),
        table_name="delivery_status_events",
    )
    op.drop_index(
        "delivery_status_event_delivery_created_at_index",
        table_name="delivery_status_events",
    )
    op.drop_table("delivery_status_events")
    op.drop_index(
        "order_status_event_order_created_at_index",
        table_name="order_status_events",
    )
    op.drop_index(
        op.f("ix_order_status_events_order_id"),
        table_name="order_status_events",
    )
    op.drop_index(
        op.f("ix_order_status_events_actor_user_id"),
        table_name="order_status_events",
    )
    op.drop_table("order_status_events")
