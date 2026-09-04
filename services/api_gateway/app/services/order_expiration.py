from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.order import Order, OrderItem, OrderStatus
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.product import ProductVariant
from app.db.models.inventory import InventoryMovementType
from app.services.inventory import apply_inventory_movement


class OrderReservationIntegrityError(RuntimeError):
    pass


async def expire_pending_orders(
    session: AsyncSession,
    now: datetime,
    limit: int,
) -> tuple[Order, ...]:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    if limit <= 0:
        raise ValueError("limit must be positive")

    orders_statement = (
        select(Order)
        .where(
            Order.status.in_(
                (
                    OrderStatus.PENDING_PAYMENT,
                    OrderStatus.AWAITING_CASH_CONFIRMATION,
                    OrderStatus.PENDING_REVIEW,
                    OrderStatus.AWAITING_PAYMENT,
                ),
            ),
            Order.reservation_expires_at <= now,
        )
        .order_by(Order.reservation_expires_at, Order.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    orders = tuple((await session.scalars(orders_statement)).all())

    if not orders:
        return ()

    order_ids = [order.id for order in orders]
    order_items_statement = (
        select(OrderItem)
        .where(OrderItem.order_id.in_(order_ids))
        .order_by(OrderItem.order_id, OrderItem.product_variant_id)
        .with_for_update()
    )
    order_items = tuple((await session.scalars(order_items_statement)).all())

    variant_ids = sorted({item.product_variant_id for item in order_items})
    variants_by_id: dict[UUID, ProductVariant] = {}
    if variant_ids:
        variants_statement = (
            select(ProductVariant)
            .where(ProductVariant.id.in_(variant_ids))
            .order_by(ProductVariant.id)
            .with_for_update()
        )
        variants = tuple((await session.scalars(variants_statement)).all())
        variants_by_id = {variant.id: variant for variant in variants}

    for item in order_items:
        variant = variants_by_id.get(item.product_variant_id)
        if variant is None:
            raise OrderReservationIntegrityError(
                "Order item product variant is missing",
            )

        if variant.reserved_quantity < item.quantity:
            raise OrderReservationIntegrityError(
                "Product variant reservation is lower than order quantity",
            )

        apply_inventory_movement(
            session=session,
            product_variant=variant,
            movement_type=InventoryMovementType.RESERVATION_RELEASED,
            stock_quantity_delta=0,
            reserved_quantity_delta=-item.quantity,
            order_id=item.order_id,
            reason="Order reservation expired",
        )

    payments_statement = (
        select(Payment)
        .where(
            Payment.order_id.in_(order_ids),
            Payment.status.in_(
                (
                    PaymentStatus.CREATING,
                    PaymentStatus.PENDING,
                ),
            ),
        )
        .with_for_update()
    )
    payments = tuple((await session.scalars(payments_statement)).all())
    for payment in payments:
        payment.status = PaymentStatus.CANCELED

    for order in orders:
        order.status = OrderStatus.EXPIRED

    await session.flush()

    return orders
