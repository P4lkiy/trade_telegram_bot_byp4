import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from app.db.models.payment_webhook import PaymentWebhookEventStatus
from app.db.session import async_session_factory, engine
from app.services.payment_webhooks import (
    mark_payment_webhook_event_for_manual_review,
    record_payment_webhook_event,
)


def test_payment_webhook_event_is_idempotent_in_database() -> None:
    async def scenario() -> None:
        now = datetime.now(UTC)

        try:
            async with async_session_factory() as session:
                try:
                    recorded = await record_payment_webhook_event(
                        session=session,
                        provider="crypto_pay",
                        provider_payment_id="invoice-123456",
                        event_type="invoice_paid",
                        expected_payment_id=uuid4(),
                        amount=262300,
                        currency="EUR",
                        provider_paid_at=now,
                    )

                    assert recorded.is_duplicate is False
                    assert recorded.event.status is PaymentWebhookEventStatus.RECEIVED

                    await mark_payment_webhook_event_for_manual_review(
                        session=session,
                        event=recorded.event,
                        review_reason="payment_not_found",
                        now=now,
                    )

                    replay = await record_payment_webhook_event(
                        session=session,
                        provider="crypto_pay",
                        provider_payment_id="invoice-123456",
                        event_type="invoice_paid",
                        expected_payment_id=uuid4(),
                        amount=262300,
                        currency="EUR",
                        provider_paid_at=now,
                    )

                    assert replay.is_duplicate is True
                    assert replay.event.id == recorded.event.id
                    assert (
                        replay.event.status is PaymentWebhookEventStatus.MANUAL_REVIEW
                    )
                    assert replay.event.review_reason == "payment_not_found"
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
