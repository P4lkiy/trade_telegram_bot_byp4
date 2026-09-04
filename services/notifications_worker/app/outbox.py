import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import asyncpg


@dataclass(frozen=True)
class OutboxNotification:
    id: UUID
    lease_id: UUID
    event_type: str
    recipient_bot: str
    recipient_telegram_user_id: int
    payload: dict[str, object]
    attempt_count: int


def _build_outbox_notification(record: asyncpg.Record) -> OutboxNotification:
    raw_payload = record["payload"]
    if isinstance(raw_payload, str):
        raw_payload = json.loads(raw_payload)

    if not isinstance(raw_payload, dict):
        raise TypeError("Notification payload must be an object")

    notification_id = record["id"]
    if not isinstance(notification_id, UUID):
        notification_id = UUID(str(notification_id))

    return OutboxNotification(
        id=notification_id,
        lease_id=UUID(str(record["lease_id"])),
        event_type=str(record["event_type"]),
        recipient_bot=str(record["recipient_bot"]),
        recipient_telegram_user_id=int(record["recipient_telegram_user_id"]),
        payload=raw_payload,
        attempt_count=int(record["attempt_count"]),
    )


async def recover_stale_notifications(
    pool: asyncpg.Pool,
    processing_timeout: timedelta,
    now: datetime | None = None,
) -> int:
    if now is None:
        now = datetime.now(UTC)

    stale_before = now - processing_timeout
    async with pool.acquire() as connection:
        result = await connection.execute(
            """
            UPDATE notification_outbox
            SET
                status = 'pending',
                available_at = $1,
                lease_id = NULL,
                locked_at = NULL,
                locked_by = NULL,
                last_error = 'Worker stopped before notification delivery completed'
            WHERE status = 'processing' AND locked_at <= $2
            """,
            now,
            stale_before,
        )

    return int(result.removeprefix("UPDATE "))


async def claim_pending_notifications(
    pool: asyncpg.Pool,
    worker_id: str,
    limit: int,
    now: datetime | None = None,
) -> tuple[OutboxNotification, ...]:
    if limit <= 0:
        raise ValueError("limit must be positive")

    if now is None:
        now = datetime.now(UTC)

    lease_id = uuid4()

    async with pool.acquire() as connection, connection.transaction():
        records = await connection.fetch(
            """
                WITH candidates AS (
                    SELECT id
                    FROM notification_outbox
                    WHERE status = 'pending' AND available_at <= $1
                    ORDER BY available_at, id
                    LIMIT $2
                    FOR UPDATE SKIP LOCKED
                )
                UPDATE notification_outbox AS notification
                SET
                    status = 'processing',
                    lease_id = $4,
                    locked_at = $1,
                    locked_by = $3,
                    attempt_count = notification.attempt_count + 1,
                    last_error = NULL
                FROM candidates
                WHERE notification.id = candidates.id
                RETURNING
                    notification.id,
                    notification.lease_id,
                    notification.event_type,
                    notification.recipient_bot,
                    notification.recipient_telegram_user_id,
                    notification.payload,
                    notification.attempt_count
            """,
            now,
            limit,
            worker_id,
            lease_id,
        )

    return tuple(_build_outbox_notification(record) for record in records)


async def get_processing_notification(
    pool: asyncpg.Pool,
    notification_id: UUID,
    lease_id: UUID,
) -> OutboxNotification | None:
    async with pool.acquire() as connection:
        record = await connection.fetchrow(
            """
            SELECT
                id,
                lease_id,
                event_type,
                recipient_bot,
                recipient_telegram_user_id,
                payload,
                attempt_count
            FROM notification_outbox
            WHERE id = $1 AND status = 'processing' AND lease_id = $2
            """,
            notification_id,
            lease_id,
        )

    if record is None:
        return None

    return _build_outbox_notification(record)


async def mark_notification_delivered(
    pool: asyncpg.Pool,
    notification_id: UUID,
    lease_id: UUID,
    now: datetime | None = None,
) -> None:
    if now is None:
        now = datetime.now(UTC)

    async with pool.acquire() as connection:
        await connection.execute(
            """
            UPDATE notification_outbox
            SET
                status = 'delivered',
                delivered_at = $2,
                lease_id = NULL,
                locked_at = NULL,
                locked_by = NULL,
                last_error = NULL
            WHERE id = $1 AND status = 'processing' AND lease_id = $3
            """,
            notification_id,
            now,
            lease_id,
        )


async def reschedule_notification(
    pool: asyncpg.Pool,
    notification_id: UUID,
    lease_id: UUID,
    retry_delay: timedelta,
    error_message: str,
    now: datetime | None = None,
) -> None:
    if now is None:
        now = datetime.now(UTC)

    async with pool.acquire() as connection:
        await connection.execute(
            """
            UPDATE notification_outbox
            SET
                status = 'pending',
                available_at = $2,
                lease_id = NULL,
                locked_at = NULL,
                locked_by = NULL,
                last_error = $3
            WHERE id = $1 AND status = 'processing' AND lease_id = $4
            """,
            notification_id,
            now + retry_delay,
            error_message[:512],
            lease_id,
        )


async def mark_notification_dead(
    pool: asyncpg.Pool,
    notification_id: UUID,
    lease_id: UUID,
    error_message: str,
) -> None:
    async with pool.acquire() as connection:
        await connection.execute(
            """
            UPDATE notification_outbox
            SET
                status = 'dead',
                lease_id = NULL,
                locked_at = NULL,
                locked_by = NULL,
                last_error = $2
            WHERE id = $1 AND status = 'processing' AND lease_id = $3
            """,
            notification_id,
            error_message[:512],
            lease_id,
        )


async def delete_expired_notifications(
    pool: asyncpg.Pool,
    delivered_before: datetime,
    dead_before: datetime,
) -> int:
    async with pool.acquire() as connection:
        result = await connection.execute(
            """
            DELETE FROM notification_outbox
            WHERE
                (status = 'delivered' AND delivered_at < $1)
                OR (status = 'dead' AND created_at < $2)
            """,
            delivered_before,
            dead_before,
        )

    return int(result.removeprefix("DELETE "))
