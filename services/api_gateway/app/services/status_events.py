import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.delivery import Delivery, DeliveryStatus
from app.db.models.order import Order, OrderStatus
from app.db.models.status_event import (
    DeliveryStatusEvent,
    OrderStatusEvent,
    StatusEventSource,
)


class StatusEventError(ValueError):
    pass


REASON_CODE_PATTERN = re.compile(r"^[a-z0-9_]{1,64}$")


@dataclass(frozen=True)
class OrderStatusHistory:
    order_events: tuple[OrderStatusEvent, ...]
    delivery_events: tuple[DeliveryStatusEvent, ...]


def record_order_status_event(
    session: AsyncSession,
    order_id: UUID,
    previous_status: OrderStatus | None,
    new_status: OrderStatus,
    actor_user_id: UUID | None,
    source: StatusEventSource,
    now: datetime,
    reason_code: str | None = None,
) -> OrderStatusEvent:
    validate_status_event(
        previous_status=previous_status,
        new_status=new_status,
        source=source,
        now=now,
        reason_code=reason_code,
        allow_same_status=False,
    )

    event = OrderStatusEvent(
        order_id=order_id,
        previous_status=previous_status,
        new_status=new_status,
        actor_user_id=actor_user_id,
        source=source.value,
        reason_code=reason_code,
        created_at=now,
    )
    session.add(event)

    return event


def record_delivery_status_event(
    session: AsyncSession,
    delivery_id: UUID,
    previous_status: DeliveryStatus | None,
    new_status: DeliveryStatus,
    actor_user_id: UUID | None,
    source: StatusEventSource,
    now: datetime,
    reason_code: str | None = None,
    tracking_number: str | None = None,
) -> DeliveryStatusEvent:
    validate_status_event(
        previous_status=previous_status,
        new_status=new_status,
        source=source,
        now=now,
        reason_code=reason_code,
        allow_same_status=reason_code == "tracking_number_updated",
    )

    event = DeliveryStatusEvent(
        delivery_id=delivery_id,
        previous_status=previous_status,
        new_status=new_status,
        actor_user_id=actor_user_id,
        source=source.value,
        reason_code=reason_code,
        tracking_number=tracking_number,
        created_at=now,
    )
    session.add(event)

    return event


def validate_status_event(
    previous_status: OrderStatus | DeliveryStatus | None,
    new_status: OrderStatus | DeliveryStatus,
    source: StatusEventSource,
    now: datetime,
    reason_code: str | None,
    allow_same_status: bool,
) -> None:
    if now.tzinfo is None or now.utcoffset() is None:
        raise StatusEventError("now must be timezone-aware")

    if not isinstance(source, StatusEventSource):
        raise StatusEventError("status event source is invalid")

    if previous_status == new_status and not allow_same_status:
        raise StatusEventError("status event must change status")

    if reason_code is not None and REASON_CODE_PATTERN.fullmatch(reason_code) is None:
        raise StatusEventError("status event reason code is invalid")


async def get_order_status_history(
    session: AsyncSession,
    order_id: UUID,
) -> OrderStatusHistory | None:
    order_exists_statement = select(Order.id).where(Order.id == order_id)
    order_id_from_database = await session.scalar(order_exists_statement)
    if order_id_from_database is None:
        return None

    order_events_statement = (
        select(OrderStatusEvent)
        .where(OrderStatusEvent.order_id == order_id)
        .order_by(OrderStatusEvent.created_at, OrderStatusEvent.id)
    )
    order_events = tuple((await session.scalars(order_events_statement)).all())

    delivery_events_statement = (
        select(DeliveryStatusEvent)
        .join(Delivery, Delivery.id == DeliveryStatusEvent.delivery_id)
        .where(Delivery.order_id == order_id)
        .order_by(DeliveryStatusEvent.created_at, DeliveryStatusEvent.id)
    )
    delivery_events = tuple((await session.scalars(delivery_events_statement)).all())

    return OrderStatusHistory(
        order_events=order_events,
        delivery_events=delivery_events,
    )
