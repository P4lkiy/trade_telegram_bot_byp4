import asyncio
from secrets import token_hex

import pytest
from sqlalchemy import select

from app.db.models.notification import (
    NotificationEventType,
    NotificationOutbox,
    NotificationOutboxStatus,
    NotificationRecipientBot,
)
from app.db.session import async_session_factory, engine
from app.services.notifications import NotificationRequest, enqueue_notification


def test_enqueue_notification_is_idempotent_per_recipient() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        request = NotificationRequest(
            event_type=NotificationEventType.ORDER_PENDING_REVIEW,
            recipient_bot=NotificationRecipientBot.ADMIN,
            recipient_telegram_user_id=18_000_000_000 + int(suffix, 16),
            idempotency_key=f"order:{suffix}:pending-review",
            payload={"order_id": "e1000000-0000-0000-0000-000000000001"},
        )

        try:
            async with async_session_factory() as session:
                try:
                    created_id = await enqueue_notification(
                        session=session,
                        request=request,
                    )
                    replayed_id = await enqueue_notification(
                        session=session,
                        request=request,
                    )

                    assert replayed_id == created_id

                    notifications = tuple(
                        (
                            await session.scalars(
                                select(NotificationOutbox).where(
                                    NotificationOutbox.id == created_id,
                                ),
                            )
                        ).all(),
                    )
                    assert len(notifications) == 1
                    assert notifications[0].status is NotificationOutboxStatus.PENDING
                    assert notifications[0].attempt_count == 0
                    assert notifications[0].payload == request.payload

                    with pytest.raises(
                        ValueError,
                        match="recipient_telegram_user_id must be positive",
                    ):
                        await enqueue_notification(
                            session=session,
                            request=NotificationRequest(
                                event_type=NotificationEventType.ORDER_ACCEPTED,
                                recipient_bot=NotificationRecipientBot.CUSTOMER,
                                recipient_telegram_user_id=0,
                                idempotency_key="invalid-recipient",
                                payload={"order_id": str(created_id)},
                            ),
                        )

                    with pytest.raises(
                        ValueError,
                        match="must contain only order_id",
                    ):
                        await enqueue_notification(
                            session=session,
                            request=NotificationRequest(
                                event_type=NotificationEventType.ORDER_ACCEPTED,
                                recipient_bot=NotificationRecipientBot.CUSTOMER,
                                recipient_telegram_user_id=(
                                    18_000_000_000 + int(suffix, 16)
                                ),
                                idempotency_key="invalid-payload",
                                payload={
                                    "order_id": str(created_id),
                                    "recipient_phone": "+10000000000",
                                },
                            ),
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
