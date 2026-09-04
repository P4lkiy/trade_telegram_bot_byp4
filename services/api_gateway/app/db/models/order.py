from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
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
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import enum_values


class OrderStatus(StrEnum):
    PENDING_REVIEW = "pending_review"
    AWAITING_PAYMENT = "awaiting_payment"

    # Kept to read orders created before the review workflow was introduced.
    PENDING_PAYMENT = "pending_payment"
    AWAITING_CASH_CONFIRMATION = "awaiting_cash_confirmation"
    PAID = "paid"
    CONFIRMED = "confirmed"
    FULFILLED = "fulfilled"
    CANCELED = "canceled"
    EXPIRED = "expired"


class OrderPaymentMethod(StrEnum):
    CASH = "cash"
    CRYPTO = "crypto"


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="order_user_id_idempotency_key_unique",
        ),
        CheckConstraint(
            "items_total_amount >= 0",
            name="order_items_total_amount_non_negative",
        ),
        CheckConstraint(
            "delivery_amount >= 0",
            name="order_delivery_amount_non_negative",
        ),
        CheckConstraint(
            "total_amount = items_total_amount + delivery_amount",
            name="order_total_amount_matches_components",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
    )
    idempotency_key: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    status: Mapped[OrderStatus] = mapped_column(
        Enum(
            OrderStatus,
            name="order_status",
            values_callable=enum_values,
        ),
        default=OrderStatus.PENDING_REVIEW,
        server_default=OrderStatus.PENDING_REVIEW.value,
        index=True,
    )
    payment_method: Mapped[OrderPaymentMethod] = mapped_column(
        Enum(
            OrderPaymentMethod,
            name="order_payment_method",
            values_callable=enum_values,
        ),
        default=OrderPaymentMethod.CRYPTO,
        server_default=OrderPaymentMethod.CRYPTO.value,
    )
    currency: Mapped[str] = mapped_column(
        String(3),
        default="EUR",
        server_default="EUR",
    )
    items_total_amount: Mapped[int] = mapped_column(Integer)
    delivery_amount: Mapped[int] = mapped_column(Integer)
    total_amount: Mapped[int] = mapped_column(Integer)
    reservation_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        index=True,
    )
    accepted_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
    )
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    canceled_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
    )
    canceled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
    )
    cancellation_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="order_item_quantity_positive",
        ),
        CheckConstraint(
            "unit_price_amount > 0",
            name="order_item_unit_price_amount_positive",
        ),
        CheckConstraint(
            "unit_cost_amount >= 0",
            name="order_item_unit_cost_amount_non_negative",
        ),
        CheckConstraint(
            "line_total_amount = unit_price_amount * quantity",
            name="order_item_line_total_matches_unit_price",
        ),
        CheckConstraint(
            "line_cost_amount = unit_cost_amount * quantity",
            name="order_item_line_cost_matches_unit_cost",
        ),
        UniqueConstraint(
            "order_id",
            "product_variant_id",
            name="order_item_order_id_product_variant_id_unique",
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
    product_variant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("product_variants.id", ondelete="RESTRICT"),
        index=True,
    )
    product_title: Mapped[str] = mapped_column(String(256))
    variant_title: Mapped[str] = mapped_column(String(256))
    sku: Mapped[str] = mapped_column(String(64))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price_amount: Mapped[int] = mapped_column(Integer)
    unit_cost_amount: Mapped[int] = mapped_column(Integer)
    line_total_amount: Mapped[int] = mapped_column(Integer)
    line_cost_amount: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
