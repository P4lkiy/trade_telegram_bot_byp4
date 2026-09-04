from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import enum_values


class PaymentWebhookEventStatus(StrEnum):
    RECEIVED = "received"
    PROCESSED = "processed"
    MANUAL_REVIEW = "manual_review"


class PaymentWebhookEvent(Base):
    __tablename__ = "payment_webhook_events"
    __table_args__ = (
        CheckConstraint(
            "length(provider) > 0",
            name="payment_webhook_event_provider_not_empty",
        ),
        CheckConstraint(
            "length(provider_payment_id) > 0",
            name="payment_webhook_event_provider_payment_id_not_empty",
        ),
        CheckConstraint(
            "amount > 0",
            name="payment_webhook_event_amount_positive",
        ),
        CheckConstraint(
            "length(currency) = 3",
            name="payment_webhook_event_currency_length",
        ),
        UniqueConstraint(
            "provider",
            "provider_payment_id",
            "event_type",
            name="payment_webhook_event_provider_delivery_unique",
        ),
        Index(
            "payment_webhook_event_manual_review_index",
            "status",
            "received_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    provider: Mapped[str] = mapped_column(String(64))
    provider_payment_id: Mapped[str] = mapped_column(String(256))
    event_type: Mapped[str] = mapped_column(String(64))
    expected_payment_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    payment_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payments.id", ondelete="SET NULL"),
        index=True,
    )
    order_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="SET NULL"),
        index=True,
    )
    amount: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    provider_paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[PaymentWebhookEventStatus] = mapped_column(
        Enum(
            PaymentWebhookEventStatus,
            name="payment_webhook_event_status",
            values_callable=enum_values,
        ),
        default=PaymentWebhookEventStatus.RECEIVED,
        server_default=PaymentWebhookEventStatus.RECEIVED.value,
        index=True,
    )
    review_reason: Mapped[str | None] = mapped_column(String(128))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
