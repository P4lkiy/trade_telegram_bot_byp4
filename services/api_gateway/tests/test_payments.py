import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from uuid import uuid4

import pytest

from app.db.models.order import Order, OrderStatus
from app.db.models.payment import PaymentStatus
from app.db.session import async_session_factory, engine
from app.payment_providers.mock import MockPaymentProvider
from app.services.payments import (
    OrderPaymentUnavailableError,
    create_payment,
)
from app.services.users import upsert_telegram_user


def test_create_payment_creates_mock_payment_and_is_idempotent() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        now = datetime.now(UTC)
        idempotency_key = uuid4()

        try:
            async with async_session_factory() as session:
                try:
                    user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=12_000_000_000 + int(suffix, 16),
                        telegram_username=f"payment_user_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    order = Order(
                        user_id=user.id,
                        idempotency_key=uuid4(),
                        status=OrderStatus.PENDING_PAYMENT,
                        currency="EUR",
                        items_total_amount=1000,
                        delivery_amount=250,
                        total_amount=1250,
                        reservation_expires_at=now + timedelta(minutes=15),
                    )
                    session.add(order)
                    await session.flush()

                    result = await create_payment(
                        session=session,
                        user_id=user.id,
                        order_id=order.id,
                        idempotency_key=idempotency_key,
                        provider=MockPaymentProvider(),
                        now=now,
                    )

                    assert result.is_reused_payment is False
                    assert result.payment.status is PaymentStatus.PENDING
                    assert result.payment.provider == "mock"
                    assert result.payment.amount == order.total_amount
                    assert result.payment.currency == order.currency
                    assert result.payment.provider_payment_id == (
                        f"mock-{result.payment.id}"
                    )
                    assert result.payment.payment_url == (
                        f"https://payments.example.test/mock/{result.payment.id}"
                    )

                    replay_result = await create_payment(
                        session=session,
                        user_id=user.id,
                        order_id=order.id,
                        idempotency_key=idempotency_key,
                        provider=MockPaymentProvider(),
                        now=now,
                    )
                    assert replay_result.is_reused_payment is True
                    assert replay_result.payment.id == result.payment.id

                    reused_result = await create_payment(
                        session=session,
                        user_id=user.id,
                        order_id=order.id,
                        idempotency_key=uuid4(),
                        provider=MockPaymentProvider(),
                        now=now,
                    )
                    assert reused_result.is_reused_payment is True
                    assert reused_result.payment.id == result.payment.id
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_create_payment_rejects_expired_or_unowned_order() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        now = datetime.now(UTC)

        try:
            async with async_session_factory() as session:
                try:
                    owner = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=13_000_000_000 + int(suffix, 16),
                        telegram_username=f"payment_owner_{suffix}",
                        first_name="Owner",
                        last_name=None,
                        language_code="ru",
                    )
                    other_user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=14_000_000_000 + int(suffix, 16),
                        telegram_username=f"payment_other_{suffix}",
                        first_name="Other",
                        last_name=None,
                        language_code="ru",
                    )
                    expired_order = Order(
                        user_id=owner.id,
                        idempotency_key=uuid4(),
                        status=OrderStatus.PENDING_PAYMENT,
                        currency="EUR",
                        items_total_amount=1000,
                        delivery_amount=0,
                        total_amount=1000,
                        reservation_expires_at=now - timedelta(seconds=1),
                    )
                    session.add(expired_order)
                    await session.flush()

                    with pytest.raises(OrderPaymentUnavailableError):
                        await create_payment(
                            session=session,
                            user_id=owner.id,
                            order_id=expired_order.id,
                            idempotency_key=uuid4(),
                            provider=MockPaymentProvider(),
                            now=now,
                        )

                    with pytest.raises(OrderPaymentUnavailableError):
                        await create_payment(
                            session=session,
                            user_id=other_user.id,
                            order_id=expired_order.id,
                            idempotency_key=uuid4(),
                            provider=MockPaymentProvider(),
                            now=now,
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
