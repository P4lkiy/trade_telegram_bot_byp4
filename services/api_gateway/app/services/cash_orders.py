from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.delivery import Delivery, DeliveryStatus
from app.db.models.inventory import InventoryMovementType
from app.db.models.order import Order, OrderItem, OrderPaymentMethod, OrderStatus
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.product import ProductVariant
from app.db.models.status_event import StatusEventSource
from app.services.inventory import apply_inventory_movement
from app.services.status_events import (
    record_delivery_status_event,
    record_order_status_event,
)


class AdminOrderNotFoundError(ValueError):
    pass


class AdminOrderUnavailableError(ValueError):
    pass


class AdminOrderReservationIntegrityError(RuntimeError):
    pass


@dataclass(frozen=True)
class AdminOrderDecision:
    order: Order
    payment: Payment | None
    is_idempotent_replay: bool


@dataclass(frozen=True)
class PendingReviewOrderDetails:
    order: Order
    items: tuple[OrderItem, ...]
    delivery: Delivery


async def get_pending_review_orders(
    session: AsyncSession,
    limit: int,
) -> tuple[PendingReviewOrderDetails, ...]:
    if limit <= 0:
        raise ValueError("limit must be positive")

    orders_statement = (
        select(Order)
        .where(Order.status == OrderStatus.PENDING_REVIEW)
        .order_by(Order.created_at, Order.id)
        .limit(limit)
    )
    orders = tuple((await session.scalars(orders_statement)).all())

    if not orders:
        return ()

    order_ids = [order.id for order in orders]
    items_statement = (
        select(OrderItem)
        .where(OrderItem.order_id.in_(order_ids))
        .order_by(OrderItem.order_id, OrderItem.created_at, OrderItem.id)
    )
    items = tuple((await session.scalars(items_statement)).all())
    items_by_order_id: defaultdict[UUID, list[OrderItem]] = defaultdict(list)
    for item in items:
        items_by_order_id[item.order_id].append(item)

    deliveries_statement = select(Delivery).where(Delivery.order_id.in_(order_ids))
    deliveries = tuple((await session.scalars(deliveries_statement)).all())
    deliveries_by_order_id = {delivery.order_id: delivery for delivery in deliveries}

    details: list[PendingReviewOrderDetails] = []
    for order in orders:
        delivery = deliveries_by_order_id.get(order.id)
        if delivery is None:
            raise AdminOrderReservationIntegrityError("Order delivery is missing")

        details.append(
            PendingReviewOrderDetails(
                order=order,
                items=tuple(items_by_order_id[order.id]),
                delivery=delivery,
            ),
        )

    return tuple(details)


async def accept_order(
    session: AsyncSession,
    order_id: UUID,
    accepted_by_user_id: UUID,
    crypto_payment_reservation_ttl_seconds: int,
    cash_payment_reservation_ttl_seconds: int,
    now: datetime,
) -> AdminOrderDecision:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    if (
        crypto_payment_reservation_ttl_seconds <= 0
        or cash_payment_reservation_ttl_seconds <= 0
    ):
        raise ValueError("payment reservation TTLs must be positive")

    order = await get_locked_order(session=session, order_id=order_id)
    payment = await get_latest_order_payment(session=session, order_id=order.id)

    if order.status is OrderStatus.AWAITING_PAYMENT:
        if order.reservation_expires_at <= now:
            raise AdminOrderUnavailableError("Order payment reservation has expired")

        return AdminOrderDecision(
            order=order,
            payment=payment,
            is_idempotent_replay=True,
        )

    if (
        order.status is not OrderStatus.PENDING_REVIEW
        or order.reservation_expires_at <= now
    ):
        raise AdminOrderUnavailableError("Order is unavailable for acceptance")

    payment_reservation_ttl_seconds = (
        cash_payment_reservation_ttl_seconds
        if order.payment_method is OrderPaymentMethod.CASH
        else crypto_payment_reservation_ttl_seconds
    )
    previous_order_status = order.status
    order.status = OrderStatus.AWAITING_PAYMENT
    order.accepted_by_user_id = accepted_by_user_id
    order.accepted_at = now
    order.reservation_expires_at = now + timedelta(
        seconds=payment_reservation_ttl_seconds,
    )

    if order.payment_method is OrderPaymentMethod.CASH:
        payment = Payment(
            order_id=order.id,
            idempotency_key=order.id,
            provider="cash",
            status=PaymentStatus.PENDING,
            amount=order.total_amount,
            currency=order.currency,
        )
        session.add(payment)

    record_order_status_event(
        session=session,
        order_id=order.id,
        previous_status=previous_order_status,
        new_status=order.status,
        actor_user_id=accepted_by_user_id,
        source=StatusEventSource.ADMIN,
        reason_code="order_accepted",
        now=now,
    )

    await session.flush()

    return AdminOrderDecision(
        order=order,
        payment=payment,
        is_idempotent_replay=False,
    )


async def confirm_cash_payment(
    session: AsyncSession,
    order_id: UUID,
    confirmed_by_user_id: UUID,
    now: datetime,
) -> AdminOrderDecision:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    order = await get_locked_order(session=session, order_id=order_id)
    if order.payment_method is not OrderPaymentMethod.CASH:
        raise AdminOrderUnavailableError("Order payment method is not cash")

    payment = await get_latest_order_payment(
        session=session,
        order_id=order.id,
        for_update=True,
    )
    if payment is None:
        raise AdminOrderReservationIntegrityError("Cash payment is missing")

    if order.status is OrderStatus.PAID and payment.status is PaymentStatus.SUCCEEDED:
        return AdminOrderDecision(
            order=order,
            payment=payment,
            is_idempotent_replay=True,
        )

    if (
        order.status is not OrderStatus.AWAITING_PAYMENT
        or order.reservation_expires_at <= now
        or payment.status is not PaymentStatus.PENDING
    ):
        raise AdminOrderUnavailableError("Cash payment is unavailable")

    order_items, variants_by_id = await get_locked_order_inventory(
        session=session,
        order_id=order.id,
    )
    decrement_reserved_inventory(
        session=session,
        order_items=order_items,
        variants_by_id=variants_by_id,
        order_id=order.id,
        payment_id=payment.id,
        actor_user_id=confirmed_by_user_id,
    )

    previous_order_status = order.status
    payment.status = PaymentStatus.SUCCEEDED
    payment.confirmed_by_user_id = confirmed_by_user_id
    payment.succeeded_at = now
    order.status = OrderStatus.PAID
    record_order_status_event(
        session=session,
        order_id=order.id,
        previous_status=previous_order_status,
        new_status=order.status,
        actor_user_id=confirmed_by_user_id,
        source=StatusEventSource.ADMIN,
        reason_code="cash_payment_confirmed",
        now=now,
    )
    await session.flush()

    return AdminOrderDecision(
        order=order,
        payment=payment,
        is_idempotent_replay=False,
    )


async def cancel_order(
    session: AsyncSession,
    order_id: UUID,
    canceled_by_user_id: UUID,
    cancellation_reason: str,
    now: datetime,
) -> AdminOrderDecision:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    order = await get_locked_order(session=session, order_id=order_id)
    payment = await get_latest_order_payment(
        session=session,
        order_id=order.id,
        for_update=True,
    )

    if order.status is OrderStatus.CANCELED:
        return AdminOrderDecision(
            order=order,
            payment=payment,
            is_idempotent_replay=True,
        )

    if order.status not in {
        OrderStatus.PENDING_REVIEW,
        OrderStatus.AWAITING_PAYMENT,
    }:
        raise AdminOrderUnavailableError("Order is unavailable for cancellation")

    order_items, variants_by_id = await get_locked_order_inventory(
        session=session,
        order_id=order.id,
    )
    release_reserved_inventory(
        session=session,
        order_items=order_items,
        variants_by_id=variants_by_id,
        order_id=order.id,
        actor_user_id=canceled_by_user_id,
        reason=f"Order canceled: {cancellation_reason}",
    )

    if payment is not None and payment.status in {
        PaymentStatus.CREATING,
        PaymentStatus.PENDING,
    }:
        payment.status = PaymentStatus.CANCELED

    delivery_statement = (
        select(Delivery).where(Delivery.order_id == order.id).with_for_update()
    )
    delivery = (await session.scalars(delivery_statement)).one_or_none()
    if delivery is None:
        raise AdminOrderReservationIntegrityError("Order delivery is missing")

    previous_delivery_status = delivery.status
    if previous_delivery_status is not DeliveryStatus.CANCELED:
        delivery.status = DeliveryStatus.CANCELED
        record_delivery_status_event(
            session=session,
            delivery_id=delivery.id,
            previous_status=previous_delivery_status,
            new_status=delivery.status,
            actor_user_id=canceled_by_user_id,
            source=StatusEventSource.ADMIN,
            reason_code="order_canceled",
            tracking_number=delivery.tracking_number,
            now=now,
        )

    previous_order_status = order.status
    order.status = OrderStatus.CANCELED
    order.canceled_by_user_id = canceled_by_user_id
    order.canceled_at = now
    order.cancellation_reason = cancellation_reason
    record_order_status_event(
        session=session,
        order_id=order.id,
        previous_status=previous_order_status,
        new_status=order.status,
        actor_user_id=canceled_by_user_id,
        source=StatusEventSource.ADMIN,
        reason_code="order_canceled",
        now=now,
    )
    await session.flush()

    return AdminOrderDecision(
        order=order,
        payment=payment,
        is_idempotent_replay=False,
    )


async def get_locked_order(
    session: AsyncSession,
    order_id: UUID,
) -> Order:
    order_statement = select(Order).where(Order.id == order_id).with_for_update()
    order = (await session.scalars(order_statement)).one_or_none()

    if order is None:
        raise AdminOrderNotFoundError("Order is missing")

    return order


async def get_latest_order_payment(
    session: AsyncSession,
    order_id: UUID,
    for_update: bool = False,
) -> Payment | None:
    payment_statement = (
        select(Payment)
        .where(Payment.order_id == order_id)
        .order_by(Payment.created_at.desc(), Payment.id.desc())
        .limit(1)
    )
    if for_update:
        payment_statement = payment_statement.with_for_update()

    return (await session.scalars(payment_statement)).one_or_none()


async def get_locked_order_inventory(
    session: AsyncSession,
    order_id: UUID,
) -> tuple[tuple[OrderItem, ...], dict[UUID, ProductVariant]]:
    order_items_statement = (
        select(OrderItem)
        .where(OrderItem.order_id == order_id)
        .order_by(OrderItem.product_variant_id)
        .with_for_update()
    )
    order_items = tuple((await session.scalars(order_items_statement)).all())

    if not order_items:
        raise AdminOrderReservationIntegrityError("Order has no items")

    variant_ids = sorted({item.product_variant_id for item in order_items})
    variants_statement = (
        select(ProductVariant)
        .where(ProductVariant.id.in_(variant_ids))
        .order_by(ProductVariant.id)
        .with_for_update()
    )
    variants = tuple((await session.scalars(variants_statement)).all())

    return order_items, {variant.id: variant for variant in variants}


def decrement_reserved_inventory(
    session: AsyncSession,
    order_items: tuple[OrderItem, ...],
    variants_by_id: dict[UUID, ProductVariant],
    order_id: UUID,
    payment_id: UUID,
    actor_user_id: UUID,
) -> None:
    for item in order_items:
        variant = variants_by_id.get(item.product_variant_id)
        if variant is None:
            raise AdminOrderReservationIntegrityError("Order item variant is missing")

        if (
            variant.stock_quantity < item.quantity
            or variant.reserved_quantity < item.quantity
        ):
            raise AdminOrderReservationIntegrityError(
                "Product variant reservation is lower than order quantity",
            )

        apply_inventory_movement(
            session=session,
            product_variant=variant,
            movement_type=InventoryMovementType.SOLD,
            stock_quantity_delta=-item.quantity,
            reserved_quantity_delta=-item.quantity,
            order_id=order_id,
            payment_id=payment_id,
            actor_user_id=actor_user_id,
            reason="Cash payment confirmed by administrator",
        )


def release_reserved_inventory(
    session: AsyncSession,
    order_items: tuple[OrderItem, ...],
    variants_by_id: dict[UUID, ProductVariant],
    order_id: UUID,
    actor_user_id: UUID,
    reason: str,
) -> None:
    for item in order_items:
        variant = variants_by_id.get(item.product_variant_id)
        if variant is None:
            raise AdminOrderReservationIntegrityError("Order item variant is missing")

        if variant.reserved_quantity < item.quantity:
            raise AdminOrderReservationIntegrityError(
                "Product variant reservation is lower than order quantity",
            )

        apply_inventory_movement(
            session=session,
            product_variant=variant,
            movement_type=InventoryMovementType.RESERVATION_RELEASED,
            stock_quantity_delta=0,
            reserved_quantity_delta=-item.quantity,
            order_id=order_id,
            actor_user_id=actor_user_id,
            reason=reason,
        )
