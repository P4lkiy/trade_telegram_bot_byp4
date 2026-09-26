import asyncio
from secrets import randbelow
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from app.db.models.notification import NotificationEventType
from app.db.session import async_session_factory, engine
from app.services import order_notifications
from app.services.users import upsert_telegram_user


def test_muted_admin_does_not_receive_new_order_notification(monkeypatch) -> None:
    async def scenario() -> None:
        enqueue = AsyncMock(return_value=uuid4())
        monkeypatch.setattr(order_notifications, "enqueue_notification", enqueue)
        session = SimpleNamespace(
            execute=AsyncMock(
                return_value=SimpleNamespace(all=lambda: [(111, False), (222, True)])
            )
        )
        ids = await order_notifications.enqueue_admin_order_notifications(
            session=session,
            order=SimpleNamespace(id=uuid4(), user_id=uuid4()),
            event_type=NotificationEventType.ORDER_PENDING_REVIEW,
            admin_telegram_user_ids={111, 222, 333},
        )
        assert len(ids) == 2
        recipients = [
            call.kwargs["request"].recipient_telegram_user_id
            for call in enqueue.await_args_list
        ]
        assert recipients == [222, 333]

    asyncio.run(scenario())


def test_muted_admin_preference_is_read_from_database() -> None:
    async def scenario() -> None:
        telegram_user_id = 25_000_000_000 + randbelow(1_000_000_000)
        try:
            async with async_session_factory() as session:
                try:
                    admin = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        telegram_username=None,
                        first_name="Admin",
                        last_name=None,
                        language_code="ru",
                    )
                    admin.admin_order_notifications_enabled = False
                    await session.flush()

                    ids = await order_notifications.enqueue_admin_order_notifications(
                        session=session,
                        order=SimpleNamespace(id=uuid4(), user_id=uuid4()),
                        event_type=NotificationEventType.ORDER_PENDING_REVIEW,
                        admin_telegram_user_ids={telegram_user_id},
                    )
                    assert ids == ()
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
