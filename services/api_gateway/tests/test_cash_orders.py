import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.db.models.order import (
    Order,
    OrderItem,
    OrderPaymentMethod,
    OrderStatus,
)
from app.db.models.delivery import (
    Delivery,
    DeliveryMethod,
    DeliveryMethodKind,
    DeliveryStatus,
)
from app.db.models.payment import PaymentStatus
from app.db.models.product import Product, ProductVariant
from app.db.models.status_event import DeliveryStatusEvent, OrderStatusEvent
from app.db.session import async_session_factory, engine
from app.services.cash_orders import (
    AdminOrderUnavailableError,
    accept_order,
    cancel_order,
    confirm_cash_payment,
)
from app.services.users import upsert_telegram_user


def test_cash_order_review_payment_and_cancellation_manage_inventory() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        now = datetime.now(UTC)

        try:
            async with async_session_factory() as session:
                try:
                    customer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=16_000_000_000 + int(suffix, 16),
                        telegram_username=f"cash_customer_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    admin = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=17_000_000_000 + int(suffix, 16),
                        telegram_username=f"cash_admin_{suffix}",
                        first_name="Admin",
                        last_name=None,
                        language_code="ru",
                    )
                    product = Product(
                        slug=f"cash-product-{suffix}",
                        title="Cash product",
                        description=None,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    delivery_method = DeliveryMethod(
                        code=f"cash-pickup-{suffix}",
                        kind=DeliveryMethodKind.PICKUP,
                        title="Store pickup",
                        description=None,
                        price_amount=0,
                        currency="EUR",
                        is_active=True,
                    )
                    session.add(delivery_method)

                    paid_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"CASH-PAID-{suffix}",
                        title="Paid variant",
                        price_amount=1000,
                        cost_amount=500,
                        currency="EUR",
                        stock_quantity=5,
                        reserved_quantity=2,
                        is_active=True,
                    )
                    canceled_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"CASH-CANCELED-{suffix}",
                        title="Canceled variant",
                        price_amount=1000,
                        cost_amount=500,
                        currency="EUR",
                        stock_quantity=4,
                        reserved_quantity=1,
                        is_active=True,
                    )
                    session.add_all([paid_variant, canceled_variant])
                    await session.flush()

                    paid_order = Order(
                        user_id=customer.id,
                        idempotency_key=uuid4(),
                        status=OrderStatus.PENDING_REVIEW,
                        payment_method=OrderPaymentMethod.CASH,
                        currency="EUR",
                        items_total_amount=2000,
                        delivery_amount=0,
                        total_amount=2000,
                        reservation_expires_at=now + timedelta(hours=1),
                    )
                    canceled_order = Order(
                        user_id=customer.id,
                        idempotency_key=uuid4(),
                        status=OrderStatus.PENDING_REVIEW,
                        payment_method=OrderPaymentMethod.CASH,
                        currency="EUR",
                        items_total_amount=1000,
                        delivery_amount=0,
                        total_amount=1000,
                        reservation_expires_at=now + timedelta(hours=1),
                    )
                    session.add_all([paid_order, canceled_order])
                    await session.flush()
                    session.add_all(
                        [
                            Delivery(
                                order_id=paid_order.id,
                                delivery_method_id=delivery_method.id,
                                method_code=delivery_method.code,
                                method_kind=delivery_method.kind,
                                method_title=delivery_method.title,
                                price_amount=0,
                                currency="EUR",
                                pickup_point_code="store-1",
                            ),
                            Delivery(
                                order_id=canceled_order.id,
                                delivery_method_id=delivery_method.id,
                                method_code=delivery_method.code,
                                method_kind=delivery_method.kind,
                                method_title=delivery_method.title,
                                price_amount=0,
                                currency="EUR",
                                pickup_point_code="store-1",
                            ),
                            OrderItem(
                                order_id=paid_order.id,
                                product_variant_id=paid_variant.id,
                                product_title=product.title,
                                variant_title=paid_variant.title,
                                sku=paid_variant.sku,
                                quantity=2,
                                unit_price_amount=1000,
                                unit_cost_amount=500,
                                line_total_amount=2000,
                                line_cost_amount=1000,
                                currency="EUR",
                            ),
                            OrderItem(
                                order_id=canceled_order.id,
                                product_variant_id=canceled_variant.id,
                                product_title=product.title,
                                variant_title=canceled_variant.title,
                                sku=canceled_variant.sku,
                                quantity=1,
                                unit_price_amount=1000,
                                unit_cost_amount=500,
                                line_total_amount=1000,
                                line_cost_amount=500,
                                currency="EUR",
                            ),
                        ],
                    )
                    await session.flush()

                    accepted = await accept_order(
                        session=session,
                        order_id=paid_order.id,
                        accepted_by_user_id=admin.id,
                        crypto_payment_reservation_ttl_seconds=900,
                        cash_payment_reservation_ttl_seconds=3600,
                        now=now,
                    )

                    assert accepted.is_idempotent_replay is False
                    assert paid_order.status is OrderStatus.AWAITING_PAYMENT
                    assert paid_order.accepted_by_user_id == admin.id
                    assert paid_order.accepted_at == now
                    assert paid_order.reservation_expires_at == now + timedelta(hours=1)
                    assert accepted.payment is not None
                    assert accepted.payment.status is PaymentStatus.PENDING
                    assert accepted.payment.provider == "cash"
                    assert paid_variant.stock_quantity == 5
                    assert paid_variant.reserved_quantity == 2

                    accepted_replay = await accept_order(
                        session=session,
                        order_id=paid_order.id,
                        accepted_by_user_id=admin.id,
                        crypto_payment_reservation_ttl_seconds=900,
                        cash_payment_reservation_ttl_seconds=3600,
                        now=now + timedelta(minutes=1),
                    )
                    assert accepted_replay.is_idempotent_replay is True
                    assert accepted_replay.payment is not None
                    assert accepted_replay.payment.id == accepted.payment.id

                    payment_confirmed = await confirm_cash_payment(
                        session=session,
                        order_id=paid_order.id,
                        confirmed_by_user_id=admin.id,
                        now=now + timedelta(minutes=2),
                    )

                    assert payment_confirmed.is_idempotent_replay is False
                    assert paid_order.status is OrderStatus.PAID
                    assert payment_confirmed.payment is not None
                    assert payment_confirmed.payment.status is PaymentStatus.SUCCEEDED
                    assert payment_confirmed.payment.confirmed_by_user_id == admin.id
                    assert paid_variant.stock_quantity == 3
                    assert paid_variant.reserved_quantity == 0

                    payment_confirmed_replay = await confirm_cash_payment(
                        session=session,
                        order_id=paid_order.id,
                        confirmed_by_user_id=admin.id,
                        now=now + timedelta(minutes=3),
                    )
                    assert payment_confirmed_replay.is_idempotent_replay is True
                    assert paid_variant.stock_quantity == 3
                    assert paid_variant.reserved_quantity == 0

                    canceled = await cancel_order(
                        session=session,
                        order_id=canceled_order.id,
                        canceled_by_user_id=admin.id,
                        cancellation_reason="order_rejected",
                        now=now,
                    )

                    assert canceled.is_idempotent_replay is False
                    assert canceled_order.status is OrderStatus.CANCELED
                    assert canceled_order.canceled_by_user_id == admin.id
                    assert canceled_order.cancellation_reason == "order_rejected"
                    assert canceled_variant.stock_quantity == 4
                    assert canceled_variant.reserved_quantity == 0
                    canceled_delivery = (
                        await session.scalars(
                            select(Delivery).where(
                                Delivery.order_id == canceled_order.id,
                            ),
                        )
                    ).one()
                    assert canceled_delivery.status is DeliveryStatus.CANCELED
                    paid_order_events = tuple(
                        (
                            await session.scalars(
                                select(OrderStatusEvent)
                                .where(OrderStatusEvent.order_id == paid_order.id)
                                .order_by(OrderStatusEvent.created_at),
                            )
                        ).all(),
                    )
                    canceled_order_events = tuple(
                        (
                            await session.scalars(
                                select(OrderStatusEvent).where(
                                    OrderStatusEvent.order_id == canceled_order.id,
                                ),
                            )
                        ).all(),
                    )
                    canceled_delivery_events = tuple(
                        (
                            await session.scalars(
                                select(DeliveryStatusEvent).where(
                                    DeliveryStatusEvent.delivery_id
                                    == canceled_delivery.id,
                                ),
                            )
                        ).all(),
                    )
                    assert [
                        (event.previous_status, event.new_status, event.reason_code)
                        for event in paid_order_events
                    ] == [
                        (
                            OrderStatus.PENDING_REVIEW,
                            OrderStatus.AWAITING_PAYMENT,
                            "order_accepted",
                        ),
                        (
                            OrderStatus.AWAITING_PAYMENT,
                            OrderStatus.PAID,
                            "cash_payment_confirmed",
                        ),
                    ]
                    assert [
                        (event.previous_status, event.new_status, event.reason_code)
                        for event in canceled_order_events
                    ] == [
                        (
                            OrderStatus.PENDING_REVIEW,
                            OrderStatus.CANCELED,
                            "order_canceled",
                        ),
                    ]
                    assert [
                        (event.previous_status, event.new_status, event.reason_code)
                        for event in canceled_delivery_events
                    ] == [
                        (
                            DeliveryStatus.PENDING,
                            DeliveryStatus.CANCELED,
                            "order_canceled",
                        ),
                    ]

                    expired_order = Order(
                        user_id=customer.id,
                        idempotency_key=uuid4(),
                        status=OrderStatus.PENDING_REVIEW,
                        payment_method=OrderPaymentMethod.CASH,
                        currency="EUR",
                        items_total_amount=0,
                        delivery_amount=0,
                        total_amount=0,
                        reservation_expires_at=now - timedelta(seconds=1),
                    )
                    session.add(expired_order)
                    await session.flush()

                    with pytest.raises(AdminOrderUnavailableError):
                        await accept_order(
                            session=session,
                            order_id=expired_order.id,
                            accepted_by_user_id=admin.id,
                            crypto_payment_reservation_ttl_seconds=900,
                            cash_payment_reservation_ttl_seconds=3600,
                            now=now,
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
