import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from uuid import uuid4

import pytest

from app.db.models.order import Order, OrderStatus
from app.db.models.payment import PaymentStatus
from app.db.session import async_session_factory, engine
from app.payment_providers.base import ProviderPaymentCreateResult
from app.services.payments import (
    PaymentCreationUnavailableError,
    OrderPaymentUnavailableError,
    complete_payment_creation,
    fail_payment_creation,
    prepare_payment,
)
from app.services.users import upsert_telegram_user


def test_prepare_and_complete_payment_creation_are_idempotent() -> None:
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

                    preparation = await prepare_payment(
                        session=session,
                        user_id=user.id,
                        order_id=order.id,
                        idempotency_key=idempotency_key,
                        provider_code="mock",
                        now=now,
                    )

                    assert preparation.is_reused_payment is False
                    assert preparation.requires_provider_creation is True
                    assert preparation.payment.status is PaymentStatus.CREATING
                    assert preparation.payment.provider == "mock"
                    assert preparation.payment.amount == order.total_amount
                    assert preparation.payment.currency == order.currency

                    await session.commit()

                    completion = await complete_payment_creation(
                        session=session,
                        payment_id=preparation.payment.id,
                        provider_result=ProviderPaymentCreateResult(
                            provider_payment_id=(f"mock-{preparation.payment.id}"),
                            payment_url=(
                                "https://payments.example.test/mock/"
                                f"{preparation.payment.id}"
                            ),
                        ),
                        now=now,
                    )
                    assert completion.order_is_available is True
                    assert completion.payment.status is PaymentStatus.PENDING
                    assert completion.payment.provider_payment_id == (
                        f"mock-{preparation.payment.id}"
                    )
                    assert completion.payment.payment_url == (
                        f"https://payments.example.test/mock/{preparation.payment.id}"
                    )

                    await session.commit()

                    replay_result = await prepare_payment(
                        session=session,
                        user_id=user.id,
                        order_id=order.id,
                        idempotency_key=idempotency_key,
                        provider_code="mock",
                        now=now,
                    )
                    assert replay_result.is_reused_payment is True
                    assert replay_result.requires_provider_creation is False
                    assert replay_result.payment.id == preparation.payment.id

                    reused_result = await prepare_payment(
                        session=session,
                        user_id=user.id,
                        order_id=order.id,
                        idempotency_key=uuid4(),
                        provider_code="mock",
                        now=now,
                    )
                    assert reused_result.is_reused_payment is True
                    assert reused_result.requires_provider_creation is False
                    assert reused_result.payment.id == preparation.payment.id
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_prepare_payment_rejects_expired_or_unowned_order() -> None:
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
                        await prepare_payment(
                            session=session,
                            user_id=owner.id,
                            order_id=expired_order.id,
                            idempotency_key=uuid4(),
                            provider_code="mock",
                            now=now,
                        )

                    with pytest.raises(OrderPaymentUnavailableError):
                        await prepare_payment(
                            session=session,
                            user_id=other_user.id,
                            order_id=expired_order.id,
                            idempotency_key=uuid4(),
                            provider_code="mock",
                            now=now,
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_failed_payment_requires_a_new_idempotency_key() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        now = datetime.now(UTC)
        idempotency_key = uuid4()

        try:
            async with async_session_factory() as session:
                try:
                    user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=16_000_000_000 + int(suffix, 16),
                        telegram_username=f"failed_payment_user_{suffix}",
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
                        delivery_amount=0,
                        total_amount=1000,
                        reservation_expires_at=now + timedelta(minutes=15),
                    )
                    session.add(order)
                    await session.flush()

                    preparation = await prepare_payment(
                        session=session,
                        user_id=user.id,
                        order_id=order.id,
                        idempotency_key=idempotency_key,
                        provider_code="mock",
                        now=now,
                    )
                    await session.commit()

                    failed_payment = await fail_payment_creation(
                        session=session,
                        payment_id=preparation.payment.id,
                        failure_code="provider_unavailable",
                        now=now,
                    )
                    assert failed_payment.status is PaymentStatus.FAILED
                    await session.commit()

                    with pytest.raises(PaymentCreationUnavailableError):
                        await prepare_payment(
                            session=session,
                            user_id=user.id,
                            order_id=order.id,
                            idempotency_key=idempotency_key,
                            provider_code="mock",
                            now=now,
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
