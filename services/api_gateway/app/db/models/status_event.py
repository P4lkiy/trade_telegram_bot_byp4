from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.delivery import DeliveryStatus
from app.db.models.order import OrderStatus
from app.db.models.user import enum_values


class StatusEventSource(StrEnum):
    CHECKOUT = "checkout"
    ADMIN = "admin"
    PAYMENT_PROVIDER = "payment_provider"
    SYSTEM = "system"


class OrderStatusEvent(Base):
    __tablename__ = "order_status_events"
    __table_args__ = (
        CheckConstraint(
            "previous_status IS NULL OR previous_status <> new_status",
            name="order_status_event_must_change_status",
        ),
        CheckConstraint(
            "source IN ('checkout', 'admin', 'payment_provider', 'system')",
            name="order_status_event_source_is_known",
        ),
        CheckConstraint(
            "reason_code IS NULL OR length(reason_code) > 0",
            name="order_status_event_reason_code_not_empty",
        ),
        Index(
            "order_status_event_order_created_at_index",
            "order_id",
            "created_at",
            "id",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        index=True,
    )
    previous_status: Mapped[OrderStatus | None] = mapped_column(
        Enum(
            OrderStatus,
            name="order_status",
            values_callable=enum_values,
        ),
    )
    new_status: Mapped[OrderStatus] = mapped_column(
        Enum(
            OrderStatus,
            name="order_status",
            values_callable=enum_values,
        ),
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
    )
    source: Mapped[str] = mapped_column(String(32))
    reason_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class DeliveryStatusEvent(Base):
    __tablename__ = "delivery_status_events"
    __table_args__ = (
        CheckConstraint(
            "previous_status IS NULL OR previous_status <> new_status "
            "OR reason_code = 'tracking_number_updated'",
            name="delivery_status_event_must_change_status",
        ),
        CheckConstraint(
            "source IN ('checkout', 'admin', 'payment_provider', 'system')",
            name="delivery_status_event_source_is_known",
        ),
        CheckConstraint(
            "reason_code IS NULL OR length(reason_code) > 0",
            name="delivery_status_event_reason_code_not_empty",
        ),
        Index(
            "delivery_status_event_delivery_created_at_index",
            "delivery_id",
            "created_at",
            "id",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    delivery_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("deliveries.id", ondelete="CASCADE"),
        index=True,
    )
    previous_status: Mapped[DeliveryStatus | None] = mapped_column(
        Enum(
            DeliveryStatus,
            name="delivery_status",
            values_callable=enum_values,
        ),
    )
    new_status: Mapped[DeliveryStatus] = mapped_column(
        Enum(
            DeliveryStatus,
            name="delivery_status",
            values_callable=enum_values,
        ),
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
    )
    source: Mapped[str] = mapped_column(String(32))
    reason_code: Mapped[str | None] = mapped_column(String(64))
    tracking_number: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
