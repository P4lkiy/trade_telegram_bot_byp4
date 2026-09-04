import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.db.models.inventory import InventoryMovement, InventoryMovementType
from app.db.models.order import Order, OrderItem, OrderStatus
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.product import Product, ProductVariant
from app.db.models.status_event import OrderStatusEvent
from app.db.session import async_session_factory, engine
from app.services.payments import (
    PaymentWebhookValidationError,
    mark_payment_succeeded,
)
from app.services.users import upsert_telegram_user


def test_payment_confirmation_commits_inventory_once() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        now = datetime.now(UTC)

        try:
            async with async_session_factory() as session:
                try:
                    user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=15_000_000_000 + int(suffix, 16),
                        telegram_username=f"confirmation_user_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    product = Product(
                        slug=f"confirmation-product-{suffix}",
                        title="Confirmation product",
                        description=None,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"CONFIRM-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=1000,
                        cost_amount=500,
                        currency="EUR",
                        stock_quantity=5,
                        reserved_quantity=2,
                        is_active=True,
                    )
                    session.add(variant)
                    await session.flush()

                    order = Order(
                        user_id=user.id,
                        idempotency_key=uuid4(),
                        status=OrderStatus.PENDING_PAYMENT,
                        currency="EUR",
                        items_total_amount=2000,
                        delivery_amount=0,
                        total_amount=2000,
                        reservation_expires_at=now + timedelta(minutes=15),
                    )
                    session.add(order)
                    await session.flush()

                    order_item = OrderItem(
                        order_id=order.id,
                        product_variant_id=variant.id,
                        product_title=product.title,
                        variant_title=variant.title,
                        sku=variant.sku,
                        quantity=2,
                        unit_price_amount=1000,
                        unit_cost_amount=500,
                        line_total_amount=2000,
                        line_cost_amount=1000,
                        currency="EUR",
                    )
                    payment = Payment(
                        order_id=order.id,
                        idempotency_key=uuid4(),
                        provider="mock",
                        status=PaymentStatus.PENDING,
                        provider_payment_id=f"mock-{suffix}",
                        payment_url="https://payments.example.test/mock/payment-1",
                        amount=2000,
                        currency="EUR",
                    )
                    session.add_all([order_item, payment])
                    await session.flush()

                    provider_paid_at = now + timedelta(minutes=2)
                    result = await mark_payment_succeeded(
                        session=session,
                        provider="mock",
                        provider_payment_id=payment.provider_payment_id,
                        amount=2000,
                        currency="EUR",
                        now=now + timedelta(minutes=20),
                        provider_paid_at=provider_paid_at,
                    )

                    assert result.is_duplicate is False
                    assert payment.status is PaymentStatus.SUCCEEDED
                    assert payment.succeeded_at == provider_paid_at
                    assert order.status is OrderStatus.PAID
                    assert variant.stock_quantity == 3
                    assert variant.reserved_quantity == 0
                    movements = tuple(
                        (
                            await session.scalars(
                                select(InventoryMovement).where(
                                    InventoryMovement.order_id == order.id,
                                ),
                            )
                        ).all(),
                    )
                    assert len(movements) == 1
                    assert movements[0].movement_type is InventoryMovementType.SOLD
                    assert movements[0].payment_id == payment.id
                    assert movements[0].stock_quantity_delta == -2
                    assert movements[0].reserved_quantity_delta == -2
                    assert movements[0].stock_quantity_after == 3
                    assert movements[0].reserved_quantity_after == 0
                    order_events = tuple(
                        (
                            await session.scalars(
                                select(OrderStatusEvent).where(
                                    OrderStatusEvent.order_id == order.id,
                                ),
                            )
                        ).all(),
                    )
                    assert [
                        (
                            event.previous_status,
                            event.new_status,
                            event.actor_user_id,
                            event.source,
                            event.reason_code,
                            event.created_at,
                        )
                        for event in order_events
                    ] == [
                        (
                            OrderStatus.PENDING_PAYMENT,
                            OrderStatus.PAID,
                            None,
                            "payment_provider",
                            "payment_confirmed",
                            provider_paid_at,
                        ),
                    ]

                    duplicate_result = await mark_payment_succeeded(
                        session=session,
                        provider="mock",
                        provider_payment_id=payment.provider_payment_id,
                        amount=2000,
                        currency="EUR",
                        now=now + timedelta(seconds=1),
                    )
                    assert duplicate_result.is_duplicate is True
                    assert variant.stock_quantity == 3
                    assert variant.reserved_quantity == 0
                    assert (
                        len(
                            (
                                await session.scalars(
                                    select(InventoryMovement).where(
                                        InventoryMovement.order_id == order.id,
                                    ),
                                )
                            ).all(),
                        )
                        == 1
                    )

                    with pytest.raises(PaymentWebhookValidationError):
                        await mark_payment_succeeded(
                            session=session,
                            provider="mock",
                            provider_payment_id=payment.provider_payment_id,
                            amount=1999,
                            currency="EUR",
                            now=now,
                        )

                    with pytest.raises(PaymentWebhookValidationError):
                        await mark_payment_succeeded(
                            session=session,
                            provider="mock",
                            provider_payment_id=payment.provider_payment_id,
                            amount=2000,
                            currency="EUR",
                            now=now,
                            expected_payment_id=uuid4(),
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
