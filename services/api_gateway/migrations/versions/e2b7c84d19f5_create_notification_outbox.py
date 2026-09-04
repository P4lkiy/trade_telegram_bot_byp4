"""create notification outbox

Revision ID: e2b7c84d19f5
Revises: d91c582ab4f0
Create Date: 2026-09-03 23:00:00.000000

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "e2b7c84d19f5"
down_revision: str | None = "d91c582ab4f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

notification_event_type = postgresql.ENUM(
    "order_pending_review",
    "order_accepted",
    "order_paid",
    "order_canceled",
    "delivery_ready",
    "delivery_shipped",
    "delivery_delivered",
    "order_expired",
    name="notification_event_type",
    create_type=False,
)
notification_recipient_bot = postgresql.ENUM(
    "customer",
    "admin",
    name="notification_recipient_bot",
    create_type=False,
)
notification_outbox_status = postgresql.ENUM(
    "pending",
    "processing",
    "delivered",
    "dead",
    name="notification_outbox_status",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    notification_event_type.create(bind, checkfirst=True)
    notification_recipient_bot.create(bind, checkfirst=True)
    notification_outbox_status.create(bind, checkfirst=True)

    op.create_table(
        "notification_outbox",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_type", notification_event_type, nullable=False),
        sa.Column("recipient_bot", notification_recipient_bot, nullable=False),
        sa.Column("recipient_telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            notification_outbox_status,
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column(
            "attempt_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=128), nullable=True),
        sa.Column("last_error", sa.String(length=512), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="notification_outbox_attempt_count_non_negative",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "event_type",
            "recipient_bot",
            "recipient_telegram_user_id",
            "idempotency_key",
            name="notification_outbox_delivery_unique",
        ),
    )
    op.create_index(
        "notification_outbox_pending_index",
        "notification_outbox",
        ["status", "available_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("notification_outbox_pending_index", table_name="notification_outbox")
    op.drop_table("notification_outbox")

    bind = op.get_bind()
    notification_outbox_status.drop(bind, checkfirst=True)
    notification_recipient_bot.drop(bind, checkfirst=True)
    notification_event_type.drop(bind, checkfirst=True)
