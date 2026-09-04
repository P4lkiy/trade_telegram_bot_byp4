import json
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.notification import (
    NotificationEventType,
    NotificationOutbox,
    NotificationRecipientBot,
)


@dataclass(frozen=True)
class NotificationRequest:
    event_type: NotificationEventType
    recipient_bot: NotificationRecipientBot
    recipient_telegram_user_id: int
    idempotency_key: str
    payload: Mapping[str, object]


async def enqueue_notification(
    session: AsyncSession,
    request: NotificationRequest,
) -> UUID:
    if request.recipient_telegram_user_id <= 0:
        raise ValueError("recipient_telegram_user_id must be positive")

    if not request.idempotency_key or len(request.idempotency_key) > 128:
        raise ValueError("idempotency_key must contain at most 128 characters")

    payload = dict(request.payload)
    if set(payload) != {"order_id"}:
        raise ValueError("notification payload must contain only order_id")

    order_id = payload["order_id"]
    if not isinstance(order_id, str):
        raise ValueError("notification order_id must be a string")

    try:
        UUID(order_id)
    except ValueError as error:
        raise ValueError("notification order_id must be a UUID") from error

    try:
        json.dumps(payload)
    except (TypeError, ValueError) as error:
        raise ValueError("notification payload must be JSON serializable") from error

    statement = (
        insert(NotificationOutbox)
        .values(
            event_type=request.event_type,
            recipient_bot=request.recipient_bot,
            recipient_telegram_user_id=request.recipient_telegram_user_id,
            idempotency_key=request.idempotency_key,
            payload=payload,
        )
        .on_conflict_do_nothing(
            constraint="notification_outbox_delivery_unique",
        )
        .returning(NotificationOutbox.id)
    )
    notification_id = (await session.execute(statement)).scalar_one_or_none()
    if notification_id is not None:
        return notification_id

    existing_statement = select(NotificationOutbox.id).where(
        NotificationOutbox.event_type == request.event_type,
        NotificationOutbox.recipient_bot == request.recipient_bot,
        NotificationOutbox.recipient_telegram_user_id
        == request.recipient_telegram_user_id,
        NotificationOutbox.idempotency_key == request.idempotency_key,
    )
    return (await session.scalars(existing_statement)).one()
