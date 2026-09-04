from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.inventory import InventoryMovement, InventoryMovementType
from app.db.models.product import ProductVariant


class InventoryMovementError(RuntimeError):
    pass


def apply_inventory_movement(
    session: AsyncSession,
    product_variant: ProductVariant,
    movement_type: InventoryMovementType,
    stock_quantity_delta: int,
    reserved_quantity_delta: int,
    order_id: UUID | None = None,
    payment_id: UUID | None = None,
    actor_user_id: UUID | None = None,
    reason: str | None = None,
) -> InventoryMovement:
    if stock_quantity_delta == 0 and reserved_quantity_delta == 0:
        raise InventoryMovementError("Inventory movement must change a quantity")

    normalized_reason = reason.strip() if reason is not None else None
    if reason is not None and not normalized_reason:
        raise InventoryMovementError("Inventory movement reason must not be empty")

    stock_quantity_after = product_variant.stock_quantity + stock_quantity_delta
    reserved_quantity_after = (
        product_variant.reserved_quantity + reserved_quantity_delta
    )
    if stock_quantity_after < 0:
        raise InventoryMovementError("Inventory stock quantity cannot be negative")
    if reserved_quantity_after < 0:
        raise InventoryMovementError("Inventory reserved quantity cannot be negative")
    if reserved_quantity_after > stock_quantity_after:
        raise InventoryMovementError(
            "Inventory reserved quantity cannot exceed stock quantity",
        )

    product_variant.stock_quantity = stock_quantity_after
    product_variant.reserved_quantity = reserved_quantity_after

    movement = InventoryMovement(
        product_variant_id=product_variant.id,
        order_id=order_id,
        payment_id=payment_id,
        actor_user_id=actor_user_id,
        movement_type=movement_type,
        stock_quantity_delta=stock_quantity_delta,
        reserved_quantity_delta=reserved_quantity_delta,
        stock_quantity_after=stock_quantity_after,
        reserved_quantity_after=reserved_quantity_after,
        reason=normalized_reason,
    )
    session.add(movement)

    return movement
