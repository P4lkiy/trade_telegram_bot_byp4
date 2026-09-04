from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.delivery import Delivery
from app.db.models.order import Order, OrderItem
from app.db.models.payment import Payment, PaymentStatus


class OrderHistoryIntegrityError(RuntimeError):
    pass


@dataclass(frozen=True)
class CustomerOrderDetails:
    order: Order
    items: tuple[OrderItem, ...]
    delivery: Delivery
    payment: Payment | None


async def get_customer_orders(
    session: AsyncSession,
    user_id: UUID,
    limit: int,
    offset: int,
) -> tuple[CustomerOrderDetails, ...]:
    orders_statement = (
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc(), Order.id.desc())
        .limit(limit)
        .offset(offset)
    )
    orders = tuple((await session.scalars(orders_statement)).all())

    return await load_customer_order_details(session=session, orders=orders)


async def get_customer_order_by_id(
    session: AsyncSession,
    user_id: UUID,
    order_id: UUID,
) -> CustomerOrderDetails | None:
    order_statement = select(Order).where(
        Order.id == order_id,
        Order.user_id == user_id,
    )
    order = (await session.scalars(order_statement)).one_or_none()

    if order is None:
        return None

    details = await load_customer_order_details(
        session=session,
        orders=(order,),
    )

    return details[0]


async def load_customer_order_details(
    session: AsyncSession,
    orders: tuple[Order, ...],
) -> tuple[CustomerOrderDetails, ...]:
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

    payments_statement = (
        select(Payment)
        .where(Payment.order_id.in_(order_ids))
        .order_by(
            Payment.order_id,
            case((Payment.status == PaymentStatus.PENDING, 0), else_=1),
            Payment.created_at.desc(),
            Payment.id.desc(),
        )
    )
    payments = tuple((await session.scalars(payments_statement)).all())
    payment_by_order_id: dict[UUID, Payment] = {}
    for payment in payments:
        payment_by_order_id.setdefault(payment.order_id, payment)

    details: list[CustomerOrderDetails] = []
    for order in orders:
        delivery = deliveries_by_order_id.get(order.id)
        if delivery is None:
            raise OrderHistoryIntegrityError("Order delivery is missing")

        details.append(
            CustomerOrderDetails(
                order=order,
                items=tuple(items_by_order_id[order.id]),
                delivery=delivery,
                payment=payment_by_order_id.get(order.id),
            ),
        )

    return tuple(details)
