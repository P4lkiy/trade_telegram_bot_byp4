from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.order import Order
from app.db.models.payment import Payment
from app.db.models.payment_webhook import (
    PaymentWebhookEvent,
    PaymentWebhookEventStatus,
)


@dataclass(frozen=True)
class RecordPaymentWebhookEventResult:
    event: PaymentWebhookEvent
    is_duplicate: bool


async def record_payment_webhook_event(
    session: AsyncSession,
    provider: str,
    provider_payment_id: str,
    event_type: str,
    expected_payment_id: UUID | None,
    amount: int,
    currency: str,
    provider_paid_at: datetime | None,
) -> RecordPaymentWebhookEventResult:
    if provider_paid_at is not None and (
        provider_paid_at.tzinfo is None or provider_paid_at.utcoffset() is None
    ):
        raise ValueError("provider_paid_at must be timezone-aware")

    event_id = uuid4()
    statement = (
        insert(PaymentWebhookEvent)
        .values(
            id=event_id,
            provider=provider,
            provider_payment_id=provider_payment_id,
            event_type=event_type,
            expected_payment_id=expected_payment_id,
            amount=amount,
            currency=currency,
            provider_paid_at=provider_paid_at,
        )
        .on_conflict_do_nothing(
            constraint="payment_webhook_event_provider_delivery_unique",
        )
        .returning(PaymentWebhookEvent.id)
    )
    created_event_id = (await session.execute(statement)).scalar_one_or_none()

    if created_event_id is None:
        existing_event_statement = select(PaymentWebhookEvent).where(
            PaymentWebhookEvent.provider == provider,
            PaymentWebhookEvent.provider_payment_id == provider_payment_id,
            PaymentWebhookEvent.event_type == event_type,
        )
        event = (await session.scalars(existing_event_statement)).one()
        return RecordPaymentWebhookEventResult(event=event, is_duplicate=True)

    event = await session.get(PaymentWebhookEvent, created_event_id)
    if event is None:
        raise RuntimeError("Recorded payment webhook event is missing")

    return RecordPaymentWebhookEventResult(event=event, is_duplicate=False)


async def mark_payment_webhook_event_processed(
    session: AsyncSession,
    event: PaymentWebhookEvent,
    payment: Payment,
    order: Order,
    now: datetime,
) -> None:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    event.payment_id = payment.id
    event.order_id = order.id
    event.status = PaymentWebhookEventStatus.PROCESSED
    event.review_reason = None
    event.processed_at = now
    await session.flush()


async def mark_payment_webhook_event_for_manual_review(
    session: AsyncSession,
    event: PaymentWebhookEvent,
    review_reason: str,
    now: datetime,
) -> None:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    event.status = PaymentWebhookEventStatus.MANUAL_REVIEW
    event.review_reason = review_reason
    event.processed_at = now
    await session.flush()
