from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import String, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.delivery import Delivery, DeliveryStatus
from app.db.models.order import Order, OrderPaymentMethod, OrderStatus

OrderBucket = Literal[
    "awaiting-payment", "paid", "processing", "ready", "completed", "cancelled"
]


@dataclass(frozen=True)
class OrderSummary:
    id: UUID
    status: OrderStatus
    delivery_status: DeliveryStatus
    payment_method: OrderPaymentMethod
    total_amount: int
    currency: str
    created_at: datetime


@dataclass(frozen=True)
class OrderSummaryPage:
    items: tuple[OrderSummary, ...]
    has_more: bool


def filter_order_bucket(statement, bucket: OrderBucket):
    if bucket == "awaiting-payment":
        return statement.where(
            Order.status.in_(
                (
                    OrderStatus.AWAITING_PAYMENT,
                    OrderStatus.PENDING_PAYMENT,
                    OrderStatus.AWAITING_CASH_CONFIRMATION,
                )
            )
        )
    if bucket == "paid":
        return statement.where(
            Order.status.in_((OrderStatus.PAID, OrderStatus.CONFIRMED))
        )
    if bucket == "processing":
        return statement.where(
            Order.status.in_((OrderStatus.PAID, OrderStatus.CONFIRMED)),
            Delivery.status.in_((DeliveryStatus.PENDING, DeliveryStatus.SHIPPED)),
        )
    if bucket == "ready":
        return statement.where(
            Order.status.in_((OrderStatus.PAID, OrderStatus.CONFIRMED)),
            Delivery.status == DeliveryStatus.READY,
        )
    if bucket == "completed":
        return statement.where(Order.status == OrderStatus.FULFILLED)
    return statement.where(Order.status == OrderStatus.CANCELED)


async def browse_admin_orders(
    session: AsyncSession,
    *,
    bucket: OrderBucket | None = None,
    query: str | None = None,
    offset: int = 0,
    limit: int = 10,
) -> OrderSummaryPage:
    statement = select(Order, Delivery.status).join(
        Delivery, Delivery.order_id == Order.id
    )
    if bucket is not None:
        statement = filter_order_bucket(statement, bucket)
    if query is not None:
        if len(query) == 36:
            statement = statement.where(Order.id == UUID(query))
        else:
            statement = statement.where(
                cast(Order.id, String).like(f"{query.lower()}%")
            )

    statement = statement.order_by(Order.created_at.desc(), Order.id.desc())
    rows = (await session.execute(statement.offset(offset).limit(limit + 1))).all()
    return OrderSummaryPage(
        items=tuple(
            OrderSummary(
                id=order.id,
                status=order.status,
                delivery_status=delivery_status,
                payment_method=order.payment_method,
                total_amount=order.total_amount,
                currency=order.currency,
                created_at=order.created_at,
            )
            for order, delivery_status in rows[:limit]
        ),
        has_more=len(rows) > limit,
    )
