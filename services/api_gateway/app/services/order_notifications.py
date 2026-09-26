from collections.abc import Collection
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.notification import (
    NotificationEventType,
    NotificationRecipientBot,
)
from app.db.models.user import User
from app.services.notifications import NotificationRequest, enqueue_notification


class OrderNotificationRecipientNotFoundError(RuntimeError):
    pass


class OrderNotificationSource(Protocol):
    id: UUID
    user_id: UUID


async def enqueue_customer_order_notification(
    session: AsyncSession,
    order: OrderNotificationSource,
    event_type: NotificationEventType,
) -> UUID | None:
    (
        customer_telegram_user_id,
        notifications_enabled,
    ) = await get_order_customer_notification_recipient(
        session=session,
        order_user_id=order.user_id,
    )
    if not notifications_enabled:
        return None

    return await enqueue_notification(
        session=session,
        request=build_order_notification_request(
            order_id=order.id,
            event_type=event_type,
            recipient_bot=NotificationRecipientBot.CUSTOMER,
            recipient_telegram_user_id=customer_telegram_user_id,
        ),
    )


async def get_order_customer_notification_recipient(
    session: AsyncSession,
    order_user_id: UUID,
) -> tuple[int, bool]:
    statement = select(
        User.telegram_user_id,
        User.order_notifications_enabled,
    ).where(User.id == order_user_id)
    recipient = (await session.execute(statement)).one_or_none()
    if recipient is None:
        raise OrderNotificationRecipientNotFoundError(
            "Order customer is missing",
        )

    return recipient.telegram_user_id, recipient.order_notifications_enabled


async def get_order_customer_telegram_user_id(
    session: AsyncSession,
    order_user_id: UUID,
) -> int:
    telegram_user_id, _ = await get_order_customer_notification_recipient(
        session=session,
        order_user_id=order_user_id,
    )
    return telegram_user_id


async def enqueue_admin_order_notifications(
    session: AsyncSession,
    order: OrderNotificationSource,
    event_type: NotificationEventType,
    admin_telegram_user_ids: Collection[int],
) -> tuple[UUID, ...]:
    if not admin_telegram_user_ids:
        raise ValueError("admin_telegram_user_ids must not be empty")

    preferences = dict(
        (
            await session.execute(
                select(
                    User.telegram_user_id,
                    User.admin_order_notifications_enabled,
                ).where(User.telegram_user_id.in_(admin_telegram_user_ids))
            )
        ).all()
    )
    notification_ids: list[UUID] = []
    for admin_telegram_user_id in sorted(admin_telegram_user_ids):
        if not preferences.get(admin_telegram_user_id, True):
            continue
        notification_ids.append(
            await enqueue_notification(
                session=session,
                request=build_order_notification_request(
                    order_id=order.id,
                    event_type=event_type,
                    recipient_bot=NotificationRecipientBot.ADMIN,
                    recipient_telegram_user_id=admin_telegram_user_id,
                ),
            ),
        )

    return tuple(notification_ids)


def build_order_notification_request(
    order_id: UUID,
    event_type: NotificationEventType,
    recipient_bot: NotificationRecipientBot,
    recipient_telegram_user_id: int,
) -> NotificationRequest:
    return NotificationRequest(
        event_type=event_type,
        recipient_bot=recipient_bot,
        recipient_telegram_user_id=recipient_telegram_user_id,
        idempotency_key=f"order:{order_id}:{event_type.value}",
        payload={"order_id": str(order_id)},
    )
