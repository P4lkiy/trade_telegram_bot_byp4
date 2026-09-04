from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.delivery import Delivery, DeliveryMethodKind, DeliveryStatus
from app.db.models.order import Order, OrderItem, OrderStatus
from app.db.models.payment import Payment, PaymentStatus


class AdminOrderDetailsNotFoundError(ValueError):
    pass


class DeliveryTransitionUnavailableError(ValueError):
    pass


class AdminOrderDetailsIntegrityError(RuntimeError):
    pass


@dataclass(frozen=True)
class AdminOrderDetails:
    order: Order
    items: tuple[OrderItem, ...]
    delivery: Delivery
    payment: Payment | None


@dataclass(frozen=True)
class DeliveryStatusUpdate:
    order: Order
    delivery: Delivery
    is_idempotent_replay: bool
    status_changed: bool = False


async def get_admin_order_details(
    session: AsyncSession,
    order_id: UUID,
) -> AdminOrderDetails:
    order_statement = select(Order).where(Order.id == order_id)
    order = (await session.scalars(order_statement)).one_or_none()
    if order is None:
        raise AdminOrderDetailsNotFoundError("Order is missing")

    items_statement = (
        select(OrderItem)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.created_at, OrderItem.id)
    )
    items = tuple((await session.scalars(items_statement)).all())
    if not items:
        raise AdminOrderDetailsIntegrityError("Order items are missing")

    delivery_statement = select(Delivery).where(Delivery.order_id == order.id)
    delivery = (await session.scalars(delivery_statement)).one_or_none()
    if delivery is None:
        raise AdminOrderDetailsIntegrityError("Order delivery is missing")

    payment_statement = (
        select(Payment)
        .where(Payment.order_id == order.id)
        .order_by(
            (Payment.status == PaymentStatus.PENDING).desc(),
            Payment.created_at.desc(),
            Payment.id.desc(),
        )
        .limit(1)
    )
    payment = (await session.scalars(payment_statement)).one_or_none()

    return AdminOrderDetails(
        order=order,
        items=items,
        delivery=delivery,
        payment=payment,
    )


async def update_delivery_status(
    session: AsyncSession,
    order_id: UUID,
    delivery_status: DeliveryStatus,
    tracking_number: str | None,
    updated_by_user_id: UUID,
    now: datetime,
) -> DeliveryStatusUpdate:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    order_statement = select(Order).where(Order.id == order_id).with_for_update()
    order = (await session.scalars(order_statement)).one_or_none()
    if order is None:
        raise AdminOrderDetailsNotFoundError("Order is missing")

    delivery_statement = (
        select(Delivery).where(Delivery.order_id == order.id).with_for_update()
    )
    delivery = (await session.scalars(delivery_statement)).one_or_none()
    if delivery is None:
        raise AdminOrderDetailsIntegrityError("Order delivery is missing")

    if tracking_number is not None:
        if delivery.method_kind is DeliveryMethodKind.PICKUP:
            raise DeliveryTransitionUnavailableError(
                "Pickup delivery does not use tracking numbers",
            )

        if delivery_status not in {DeliveryStatus.SHIPPED, DeliveryStatus.DELIVERED}:
            raise DeliveryTransitionUnavailableError(
                "Tracking number can be set only when shipping or delivering",
            )

    if delivery.status is delivery_status:
        if tracking_number is not None and tracking_number != delivery.tracking_number:
            delivery.tracking_number = tracking_number
            delivery.updated_by_user_id = updated_by_user_id
            await session.flush()
            return DeliveryStatusUpdate(
                order=order,
                delivery=delivery,
                is_idempotent_replay=False,
                status_changed=False,
            )

        return DeliveryStatusUpdate(
            order=order,
            delivery=delivery,
            is_idempotent_replay=True,
            status_changed=False,
        )

    if order.status is not OrderStatus.PAID:
        raise DeliveryTransitionUnavailableError(
            "Only paid orders can be prepared for delivery",
        )

    allowed_next_statuses = build_allowed_next_delivery_statuses(
        delivery.method_kind,
        delivery.status,
    )
    if delivery_status not in allowed_next_statuses:
        raise DeliveryTransitionUnavailableError("Delivery transition is unavailable")

    delivery.status = delivery_status
    if tracking_number is not None:
        delivery.tracking_number = tracking_number
    delivery.updated_by_user_id = updated_by_user_id

    if delivery_status is DeliveryStatus.SHIPPED:
        delivery.shipped_at = now

    if delivery_status is DeliveryStatus.DELIVERED:
        delivery.delivered_at = now
        order.status = OrderStatus.FULFILLED

    await session.flush()

    return DeliveryStatusUpdate(
        order=order,
        delivery=delivery,
        is_idempotent_replay=False,
        status_changed=True,
    )


def build_allowed_next_delivery_statuses(
    delivery_kind: DeliveryMethodKind,
    current_status: DeliveryStatus,
) -> frozenset[DeliveryStatus]:
    if delivery_kind is DeliveryMethodKind.PICKUP:
        return {
            DeliveryStatus.PENDING: frozenset({DeliveryStatus.READY}),
            DeliveryStatus.READY: frozenset({DeliveryStatus.DELIVERED}),
        }.get(current_status, frozenset())

    return {
        DeliveryStatus.PENDING: frozenset({DeliveryStatus.READY}),
        DeliveryStatus.READY: frozenset({DeliveryStatus.SHIPPED}),
        DeliveryStatus.SHIPPED: frozenset({DeliveryStatus.DELIVERED}),
    }.get(current_status, frozenset())
