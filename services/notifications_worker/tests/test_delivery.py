import asyncio
import json
from uuid import uuid4

import asyncpg
import httpx

from app.core.config import get_settings
from app.outbox import claim_pending_notifications
from app.worker import deliver_notification


def test_deliver_notification_sends_message_and_marks_outbox_delivered() -> None:
    async def scenario() -> None:
        settings = get_settings()
        notification_id = uuid4()
        order_id = uuid4()
        requests: list[httpx.Request] = []
        pool = await asyncpg.create_pool(
            dsn=settings.asyncpg_database_url,
            min_size=1,
            max_size=1,
        )

        try:
            async with pool.acquire() as connection:
                await connection.execute(
                    "CREATE TEMP TABLE notification_outbox "
                    "(LIKE public.notification_outbox INCLUDING ALL)"
                )
                await connection.execute(
                    """
                    INSERT INTO notification_outbox (
                        id,
                        event_type,
                        recipient_bot,
                        recipient_telegram_user_id,
                        idempotency_key,
                        payload
                    )
                    VALUES ($1, 'order_pending_review', 'admin', 20_000_000_000, $2, $3::jsonb)
                    """,
                    notification_id,
                    f"delivery-test:{notification_id}",
                    json.dumps({"order_id": str(order_id)}),
                )

            claimed = await claim_pending_notifications(
                pool=pool,
                worker_id="delivery-test",
                limit=1,
            )
            assert len(claimed) == 1

            def handler(request: httpx.Request) -> httpx.Response:
                requests.append(request)
                return httpx.Response(200, json={"ok": True})

            transport = httpx.MockTransport(handler)
            async with httpx.AsyncClient(transport=transport) as client:
                await deliver_notification(
                    {
                        "settings": settings,
                        "database_pool": pool,
                        "http_client": client,
                    },
                    str(notification_id),
                    str(claimed[0].lease_id),
                )

            assert json.loads(requests[0].content) == {
                "chat_id": 20_000_000_000,
                "text": f"Новый заказ #{order_id.hex[:8].upper()} ожидает рассмотрения.",
                "reply_markup": {
                    "inline_keyboard": [
                        [
                            {
                                "text": "📦 Открыть заказ",
                                "callback_data": f"admin:order:{order_id}",
                            }
                        ]
                    ]
                },
            }

            async with pool.acquire() as connection:
                status = await connection.fetchval(
                    "SELECT status FROM notification_outbox WHERE id = $1",
                    notification_id,
                )
            assert status == "delivered"
        finally:
            async with pool.acquire() as connection:
                await connection.execute(
                    "DELETE FROM notification_outbox WHERE id = $1",
                    notification_id,
                )
            await pool.close()

    asyncio.run(scenario())
