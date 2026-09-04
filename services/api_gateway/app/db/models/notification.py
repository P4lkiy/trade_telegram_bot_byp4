from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import enum_values


class NotificationEventType(StrEnum):
    ORDER_PENDING_REVIEW = "order_pending_review"
    ORDER_ACCEPTED = "order_accepted"
    ORDER_PAID = "order_paid"
    ORDER_CANCELED = "order_canceled"
    DELIVERY_READY = "delivery_ready"
    DELIVERY_SHIPPED = "delivery_shipped"
    DELIVERY_DELIVERED = "delivery_delivered"
    ORDER_EXPIRED = "order_expired"


class NotificationRecipientBot(StrEnum):
    CUSTOMER = "customer"
    ADMIN = "admin"


class NotificationOutboxStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    DELIVERED = "delivered"
    DEAD = "dead"


class NotificationOutbox(Base):
    __tablename__ = "notification_outbox"
    __table_args__ = (
        CheckConstraint(
            "attempt_count >= 0",
            name="notification_outbox_attempt_count_non_negative",
        ),
        UniqueConstraint(
            "event_type",
            "recipient_bot",
            "recipient_telegram_user_id",
            "idempotency_key",
            name="notification_outbox_delivery_unique",
        ),
        Index(
            "notification_outbox_pending_index",
            "status",
            "available_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    event_type: Mapped[NotificationEventType] = mapped_column(
        Enum(
            NotificationEventType,
            name="notification_event_type",
            values_callable=enum_values,
        ),
    )
    recipient_bot: Mapped[NotificationRecipientBot] = mapped_column(
        Enum(
            NotificationRecipientBot,
            name="notification_recipient_bot",
            values_callable=enum_values,
        ),
    )
    recipient_telegram_user_id: Mapped[int] = mapped_column(BigInteger)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)
    status: Mapped[NotificationOutboxStatus] = mapped_column(
        Enum(
            NotificationOutboxStatus,
            name="notification_outbox_status",
            values_callable=enum_values,
        ),
        default=NotificationOutboxStatus.PENDING,
        server_default=NotificationOutboxStatus.PENDING.value,
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    lease_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(128))
    last_error: Mapped[str | None] = mapped_column(String(512))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
