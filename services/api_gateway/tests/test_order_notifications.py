import asyncio
from secrets import token_hex
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import select

from app.db.models.notification import (
    NotificationEventType,
    NotificationOutbox,
    NotificationOutboxStatus,
    NotificationRecipientBot,
)
from app.db.session import async_session_factory, engine
from app.services.order_notifications import (
    enqueue_admin_order_notifications,
    enqueue_customer_order_notification,
)
from app.services.users import (
    set_user_order_notifications_enabled,
    upsert_telegram_user,
)


def test_order_notifications_enqueue_minimal_idempotent_messages() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        customer_telegram_user_id = 18_000_000_000 + int(suffix, 16)
        order_id = uuid4()

        try:
            async with async_session_factory() as session:
                try:
                    customer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=customer_telegram_user_id,
                        telegram_username=f"notification_customer_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    order = SimpleNamespace(id=order_id, user_id=customer.id)

                    created_customer_id = await enqueue_customer_order_notification(
                        session=session,
                        order=order,
                        event_type=NotificationEventType.ORDER_PAID,
                    )
                    replayed_customer_id = await enqueue_customer_order_notification(
                        session=session,
                        order=order,
                        event_type=NotificationEventType.ORDER_PAID,
                    )
                    admin_notification_ids = await enqueue_admin_order_notifications(
                        session=session,
                        order=order,
                        event_type=NotificationEventType.ORDER_PENDING_REVIEW,
                        admin_telegram_user_ids={222, 111},
                    )

                    assert replayed_customer_id == created_customer_id
                    assert len(admin_notification_ids) == 2

                    notifications = tuple(
                        (
                            await session.scalars(
                                select(NotificationOutbox)
                                .where(
                                    NotificationOutbox.id.in_(
                                        (created_customer_id, *admin_notification_ids),
                                    )
                                )
                                .order_by(
                                    NotificationOutbox.recipient_telegram_user_id
                                ),
                            )
                        ).all(),
                    )
                    assert len(notifications) == 3
                    assert {
                        notification.recipient_telegram_user_id
                        for notification in notifications
                    } == {111, 222, customer_telegram_user_id}
                    assert all(
                        notification.status is NotificationOutboxStatus.PENDING
                        for notification in notifications
                    )
                    assert all(
                        notification.payload == {"order_id": str(order_id)}
                        for notification in notifications
                    )
                    assert any(
                        notification.recipient_bot is NotificationRecipientBot.CUSTOMER
                        and notification.event_type is NotificationEventType.ORDER_PAID
                        for notification in notifications
                    )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_customer_order_notification_respects_user_preference() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        customer_telegram_user_id = 19_000_000_000 + int(suffix, 16)
        order_id = uuid4()

        try:
            async with async_session_factory() as session:
                try:
                    customer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=customer_telegram_user_id,
                        telegram_username=f"silent_customer_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    await set_user_order_notifications_enabled(
                        session=session,
                        telegram_user_id=customer_telegram_user_id,
                        enabled=False,
                    )

                    notification_id = await enqueue_customer_order_notification(
                        session=session,
                        order=SimpleNamespace(id=order_id, user_id=customer.id),
                        event_type=NotificationEventType.ORDER_PAID,
                    )

                    assert notification_id is None
                    matching_notifications = tuple(
                        (
                            await session.scalars(
                                select(NotificationOutbox).where(
                                    NotificationOutbox.recipient_telegram_user_id
                                    == customer_telegram_user_id,
                                    NotificationOutbox.idempotency_key
                                    == f"order:{order_id}:order_paid",
                                )
                            )
                        ).all(),
                    )
                    assert matching_notifications == ()
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
