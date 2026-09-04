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
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.user import enum_values


class InventoryMovementType(StrEnum):
    OPENING_BALANCE = "opening_balance"
    INITIAL_STOCK = "initial_stock"
    ADJUSTMENT = "adjustment"
    RESERVED = "reserved"
    RESERVATION_RELEASED = "reservation_released"
    SOLD = "sold"
    RETURNED = "returned"


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint(
            "stock_quantity_delta <> 0 OR reserved_quantity_delta <> 0",
            name="inventory_movement_has_quantity_change",
        ),
        CheckConstraint(
            "stock_quantity_after >= 0",
            name="inventory_movement_stock_quantity_after_non_negative",
        ),
        CheckConstraint(
            "reserved_quantity_after >= 0",
            name="inventory_movement_reserved_quantity_after_non_negative",
        ),
        CheckConstraint(
            "reserved_quantity_after <= stock_quantity_after",
            name="inventory_movement_reserved_quantity_after_not_above_stock",
        ),
        CheckConstraint(
            "reason IS NULL OR length(reason) > 0",
            name="inventory_movement_reason_not_empty",
        ),
        Index(
            "inventory_movement_variant_created_at_index",
            "product_variant_id",
            "created_at",
        ),
        Index(
            "inventory_movement_order_created_at_index",
            "order_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    product_variant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("product_variants.id", ondelete="RESTRICT"),
        index=True,
    )
    order_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        index=True,
    )
    payment_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payments.id", ondelete="RESTRICT"),
        index=True,
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
    )
    movement_type: Mapped[InventoryMovementType] = mapped_column(
        Enum(
            InventoryMovementType,
            name="inventory_movement_type",
            values_callable=enum_values,
        ),
    )
    stock_quantity_delta: Mapped[int] = mapped_column(Integer)
    reserved_quantity_delta: Mapped[int] = mapped_column(Integer)
    stock_quantity_after: Mapped[int] = mapped_column(Integer)
    reserved_quantity_after: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
