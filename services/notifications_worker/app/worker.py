import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar, cast
from uuid import UUID

import asyncpg
import httpx
from arq import cron
from arq.connections import ArqRedis, RedisSettings, create_pool

from app.core.config import Settings, get_settings
from app.outbox import (
    claim_pending_notifications,
    delete_expired_notifications,
    get_processing_notification,
    mark_notification_dead,
    mark_notification_delivered,
    recover_stale_notifications,
    reschedule_notification,
)
from app.retry import build_retry_delay
from app.telegram import TelegramDeliveryError, TelegramNotifier
from app.templates import (
    NotificationTemplateError,
    build_notification_reply_markup,
    render_notification_text,
)

logger = logging.getLogger(__name__)


def serialize_arq_job(data: dict[str, Any]) -> bytes:
    return json.dumps(data, separators=(",", ":")).encode("utf-8")


def deserialize_arq_job(value: bytes) -> dict[str, Any]:
    data = json.loads(value)
    if not isinstance(data, dict):
        raise TypeError("ARQ job data must be an object")

    return data


def get_context_settings(context: dict[str, Any]) -> Settings:
    return cast(Settings, context["settings"])


def get_database_pool(context: dict[str, Any]) -> asyncpg.Pool:
    return cast(asyncpg.Pool, context["database_pool"])


def get_http_client(context: dict[str, Any]) -> httpx.AsyncClient:
    return cast(httpx.AsyncClient, context["http_client"])


def get_queue_redis(context: dict[str, Any]) -> ArqRedis:
    return cast(ArqRedis, context["queue_redis"])


async def startup(context: dict[str, Any]) -> None:
    settings = get_settings()
    context["settings"] = settings
    context["database_pool"] = await asyncpg.create_pool(
        dsn=settings.asyncpg_database_url,
        min_size=1,
        max_size=5,
    )
    context["http_client"] = httpx.AsyncClient(
        timeout=httpx.Timeout(settings.notification_telegram_timeout_seconds),
    )
    context["queue_redis"] = await create_pool(
        RedisSettings.from_dsn(settings.redis_url.get_secret_value()),
        job_serializer=serialize_arq_job,
        job_deserializer=deserialize_arq_job,
    )


async def shutdown(context: dict[str, Any]) -> None:
    http_client = get_http_client(context)
    database_pool = get_database_pool(context)
    queue_redis = get_queue_redis(context)

    await http_client.aclose()
    await database_pool.close()
    await queue_redis.aclose()


async def dispatch_notification_outbox(context: dict[str, Any]) -> None:
    settings = get_context_settings(context)
    database_pool = get_database_pool(context)

    recovered_count = await recover_stale_notifications(
        pool=database_pool,
        processing_timeout=timedelta(
            seconds=settings.notification_processing_timeout_seconds,
        ),
    )
    if recovered_count:
        logger.warning("Recovered %s stale notification deliveries", recovered_count)

    notifications = await claim_pending_notifications(
        pool=database_pool,
        worker_id=settings.notification_worker_id,
        limit=settings.notification_outbox_batch_size,
    )
    queue_redis = get_queue_redis(context)
    for notification in notifications:
        await queue_redis.enqueue_job(
            "deliver_notification",
            str(notification.id),
            str(notification.lease_id),
            _job_id=f"notification:{notification.id}:{notification.lease_id}",
        )


async def deliver_notification(
    context: dict[str, Any],
    notification_id: str,
    lease_id: str,
) -> None:
    try:
        parsed_notification_id = UUID(notification_id)
        parsed_lease_id = UUID(lease_id)
    except ValueError:
        logger.error("Discarded notification job with invalid identifiers")
        return

    database_pool = get_database_pool(context)
    notification = await get_processing_notification(
        pool=database_pool,
        notification_id=parsed_notification_id,
        lease_id=parsed_lease_id,
    )
    if notification is None:
        return

    try:
        text = render_notification_text(notification)
        reply_markup = build_notification_reply_markup(notification)
    except NotificationTemplateError as error:
        await mark_notification_dead(
            pool=database_pool,
            notification_id=notification.id,
            lease_id=notification.lease_id,
            error_message=str(error),
        )
        return

    settings = get_context_settings(context)
    bot_token = (
        settings.customer_bot_token.get_secret_value()
        if notification.recipient_bot == "customer"
        else settings.admin_bot_token.get_secret_value()
    )

    try:
        notifier = TelegramNotifier(get_http_client(context))
        await notifier.send_text(
            bot_token=bot_token,
            recipient_telegram_user_id=notification.recipient_telegram_user_id,
            text=text,
            reply_markup=reply_markup,
        )
    except TelegramDeliveryError as error:
        if not error.retryable:
            await mark_notification_dead(
                pool=database_pool,
                notification_id=notification.id,
                lease_id=notification.lease_id,
                error_message=str(error),
            )
            return

        if notification.attempt_count >= settings.notification_max_attempts:
            await mark_notification_dead(
                pool=database_pool,
                notification_id=notification.id,
                lease_id=notification.lease_id,
                error_message="Notification retry limit reached",
            )
            return

        retry_delay = build_retry_delay(
            attempt_count=notification.attempt_count,
            base_delay_seconds=settings.notification_retry_delay_seconds,
            max_delay_seconds=settings.notification_max_retry_delay_seconds,
        )
        if error.retry_after_seconds is not None:
            retry_delay = max(
                retry_delay,
                timedelta(seconds=error.retry_after_seconds),
            )
        await reschedule_notification(
            pool=database_pool,
            notification_id=notification.id,
            lease_id=notification.lease_id,
            retry_delay=retry_delay,
            error_message=str(error),
        )
    except httpx.HTTPError as error:
        if notification.attempt_count >= settings.notification_max_attempts:
            await mark_notification_dead(
                pool=database_pool,
                notification_id=notification.id,
                lease_id=notification.lease_id,
                error_message="Notification retry limit reached",
            )
            return

        await reschedule_notification(
            pool=database_pool,
            notification_id=notification.id,
            lease_id=notification.lease_id,
            retry_delay=build_retry_delay(
                attempt_count=notification.attempt_count,
                base_delay_seconds=settings.notification_retry_delay_seconds,
                max_delay_seconds=settings.notification_max_retry_delay_seconds,
            ),
            error_message=error.__class__.__name__,
        )
    else:
        await mark_notification_delivered(
            pool=database_pool,
            notification_id=notification.id,
            lease_id=notification.lease_id,
        )


async def cleanup_notification_outbox(context: dict[str, Any]) -> None:
    settings = get_context_settings(context)
    now = datetime.now(UTC)
    deleted_count = await delete_expired_notifications(
        pool=get_database_pool(context),
        delivered_before=now
        - timedelta(days=settings.notification_delivered_retention_days),
        dead_before=now - timedelta(days=settings.notification_dead_retention_days),
    )
    if deleted_count:
        logger.info("Deleted %s expired notification records", deleted_count)


class WorkerSettings:
    functions: ClassVar = [deliver_notification]
    cron_jobs: ClassVar = [
        cron(
            dispatch_notification_outbox,
            second={0, 10, 20, 30, 40, 50},
        ),
        cron(cleanup_notification_outbox, hour=3, minute=17),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(
        get_settings().redis_url.get_secret_value(),
    )
    job_serializer = serialize_arq_job
    job_deserializer = deserialize_arq_job
    job_timeout = 30
    max_jobs = 10
    max_tries = 3
    keep_result = 0
