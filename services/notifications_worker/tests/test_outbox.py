import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import asyncpg

from app.core.config import get_settings
from app.outbox import (
    claim_pending_notifications,
    delete_expired_notifications,
    get_processing_notification,
    mark_notification_delivered,
    reschedule_notification,
)


def test_outbox_claim_retry_and_delivery_lifecycle() -> None:
    async def scenario() -> None:
        settings = get_settings()
        notification_id = uuid4()
        now = datetime.now(UTC)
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
                        payload,
                        available_at
                    )
                    VALUES (
                        $1,
                        'order_accepted',
                        'customer',
                        19_000_000_000,
                        $2,
                        $3::jsonb,
                        $4
                    )
                    """,
                    notification_id,
                    f"worker-test:{notification_id}",
                    json.dumps({"order_id": str(uuid4())}),
                    now,
                )

            claimed = await claim_pending_notifications(
                pool=pool,
                worker_id="worker-test",
                limit=10,
                now=now,
            )
            assert len(claimed) == 1
            assert claimed[0].id == notification_id
            assert claimed[0].attempt_count == 1
            first_lease_id = claimed[0].lease_id

            retry_delay = timedelta(seconds=30)
            await reschedule_notification(
                pool=pool,
                notification_id=notification_id,
                lease_id=first_lease_id,
                retry_delay=retry_delay,
                error_message="temporary outage",
                now=now,
            )

            assert (
                await claim_pending_notifications(
                    pool=pool,
                    worker_id="worker-test",
                    limit=10,
                    now=now,
                )
                == ()
            )

            retried = await claim_pending_notifications(
                pool=pool,
                worker_id="worker-test",
                limit=10,
                now=now + retry_delay,
            )
            assert len(retried) == 1
            assert retried[0].attempt_count == 2
            assert retried[0].lease_id != first_lease_id

            assert (
                await get_processing_notification(
                    pool=pool,
                    notification_id=notification_id,
                    lease_id=first_lease_id,
                )
                is None
            )

            await mark_notification_delivered(
                pool=pool,
                notification_id=notification_id,
                lease_id=first_lease_id,
                now=now + retry_delay,
            )

            await mark_notification_delivered(
                pool=pool,
                notification_id=notification_id,
                lease_id=retried[0].lease_id,
                now=now + retry_delay,
            )

            async with pool.acquire() as connection:
                row = await connection.fetchrow(
                    """
                    SELECT status, attempt_count, delivered_at, lease_id, locked_at, locked_by
                    FROM notification_outbox
                    WHERE id = $1
                    """,
                    notification_id,
                )
            assert row is not None
            assert row["status"] == "delivered"
            assert row["attempt_count"] == 2
            assert row["delivered_at"] == now + retry_delay
            assert row["lease_id"] is None
            assert row["locked_at"] is None
            assert row["locked_by"] is None

            deleted_count = await delete_expired_notifications(
                pool=pool,
                delivered_before=now + retry_delay + timedelta(seconds=1),
                dead_before=now,
            )
            assert deleted_count == 1
        finally:
            async with pool.acquire() as connection:
                await connection.execute(
                    "DELETE FROM notification_outbox WHERE id = $1",
                    notification_id,
                )
            await pool.close()

    asyncio.run(scenario())
