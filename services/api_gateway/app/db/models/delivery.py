from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import enum_values


class DeliveryMethodKind(StrEnum):
    PICKUP = "pickup"
    COURIER = "courier"
    POSTAL = "postal"


class DeliveryStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELED = "canceled"


delivery_method_kind_enum = Enum(
    DeliveryMethodKind,
    name="delivery_method_kind",
    values_callable=enum_values,
)

delivery_status_enum = Enum(
    DeliveryStatus,
    name="delivery_status",
    values_callable=enum_values,
)


class DeliveryMethod(Base):
    __tablename__ = "delivery_methods"
    __table_args__ = (
        CheckConstraint(
            "length(code) > 0",
            name="delivery_method_code_not_empty",
        ),
        CheckConstraint(
            "length(title) > 0",
            name="delivery_method_title_not_empty",
        ),
        CheckConstraint(
            "price_amount >= 0",
            name="delivery_method_price_amount_non_negative",
        ),
        CheckConstraint(
            "sort_order >= 0",
            name="delivery_method_sort_order_non_negative",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    code: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        index=True,
    )
    kind: Mapped[DeliveryMethodKind] = mapped_column(
        delivery_method_kind_enum,
    )
    title: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)
    price_amount: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
    )
    currency: Mapped[str] = mapped_column(
        String(3),
        default="EUR",
        server_default="EUR",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class Delivery(Base):
    __tablename__ = "deliveries"
    __table_args__ = (
        CheckConstraint(
            "length(method_code) > 0",
            name="delivery_method_code_snapshot_not_empty",
        ),
        CheckConstraint(
            "length(method_title) > 0",
            name="delivery_method_title_snapshot_not_empty",
        ),
        CheckConstraint(
            "price_amount >= 0",
            name="delivery_price_amount_non_negative",
        ),
        UniqueConstraint(
            "order_id",
            name="delivery_order_id_unique",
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
    )
    delivery_method_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("delivery_methods.id", ondelete="RESTRICT"),
        index=True,
    )
    method_code: Mapped[str] = mapped_column(String(64))
    method_kind: Mapped[DeliveryMethodKind] = mapped_column(
        delivery_method_kind_enum,
    )
    method_title: Mapped[str] = mapped_column(String(128))
    status: Mapped[DeliveryStatus] = mapped_column(
        delivery_status_enum,
        default=DeliveryStatus.PENDING,
        server_default=DeliveryStatus.PENDING.value,
        index=True,
    )
    price_amount: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))

    recipient_name_encrypted: Mapped[str | None] = mapped_column(Text)
    recipient_phone_encrypted: Mapped[str | None] = mapped_column(Text)
    address_encrypted: Mapped[str | None] = mapped_column(Text)
    pickup_point_code: Mapped[str | None] = mapped_column(String(128))
    tracking_number: Mapped[str | None] = mapped_column(String(128))
    updated_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
    )

    shipped_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
