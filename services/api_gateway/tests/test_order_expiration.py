import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from uuid import uuid4

from sqlalchemy import select

from app.db.models.inventory import InventoryMovement, InventoryMovementType
from app.db.models.order import Order, OrderItem, OrderPaymentMethod, OrderStatus
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.product import Product, ProductVariant
from app.db.models.status_event import OrderStatusEvent
from app.db.session import async_session_factory, engine
from app.services.order_expiration import expire_pending_orders
from app.services.users import upsert_telegram_user


def test_expire_pending_orders_releases_only_expired_reservations() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        now = datetime(2000, 1, 1, tzinfo=UTC)

        try:
            async with async_session_factory() as session:
                try:
                    user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=11_000_000_000 + int(suffix, 16),
                        telegram_username=f"expiration_user_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    product = Product(
                        slug=f"expiration-product-{suffix}",
                        title="Expiration product",
                        description=None,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    expired_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"EXPIRED-{suffix}",
                        title="Expired variant",
                        price_amount=1000,
                        cost_amount=500,
                        currency="EUR",
                        stock_quantity=10,
                        reserved_quantity=2,
                        is_active=True,
                    )
                    future_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"FUTURE-{suffix}",
                        title="Future variant",
                        price_amount=1000,
                        cost_amount=500,
                        currency="EUR",
                        stock_quantity=10,
                        reserved_quantity=1,
                        is_active=True,
                    )
                    paid_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"PAID-{suffix}",
                        title="Paid variant",
                        price_amount=1000,
                        cost_amount=500,
                        currency="EUR",
                        stock_quantity=10,
                        reserved_quantity=3,
                        is_active=True,
                    )
                    expired_cash_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"EXPIRED-CASH-{suffix}",
                        title="Expired cash variant",
                        price_amount=1000,
                        cost_amount=500,
                        currency="EUR",
                        stock_quantity=10,
                        reserved_quantity=1,
                        is_active=True,
                    )
                    session.add_all(
                        [
                            expired_variant,
                            future_variant,
                            paid_variant,
                            expired_cash_variant,
                        ],
                    )
                    await session.flush()

                    expired_order = Order(
                        user_id=user.id,
                        idempotency_key=uuid4(),
                        status=OrderStatus.PENDING_REVIEW,
                        currency="EUR",
                        items_total_amount=2000,
                        delivery_amount=0,
                        total_amount=2000,
                        reservation_expires_at=now - timedelta(minutes=1),
                    )
                    future_order = Order(
                        user_id=user.id,
                        idempotency_key=uuid4(),
                        status=OrderStatus.PENDING_PAYMENT,
                        currency="EUR",
                        items_total_amount=1000,
                        delivery_amount=0,
                        total_amount=1000,
                        reservation_expires_at=now + timedelta(minutes=1),
                    )
                    paid_order = Order(
                        user_id=user.id,
                        idempotency_key=uuid4(),
                        status=OrderStatus.PAID,
                        currency="EUR",
                        items_total_amount=3000,
                        delivery_amount=0,
                        total_amount=3000,
                        reservation_expires_at=now - timedelta(minutes=1),
                    )
                    expired_cash_order = Order(
                        user_id=user.id,
                        idempotency_key=uuid4(),
                        status=OrderStatus.PENDING_REVIEW,
                        payment_method=OrderPaymentMethod.CASH,
                        currency="EUR",
                        items_total_amount=1000,
                        delivery_amount=0,
                        total_amount=1000,
                        reservation_expires_at=now - timedelta(minutes=1),
                    )
                    session.add_all(
                        [
                            expired_order,
                            future_order,
                            paid_order,
                            expired_cash_order,
                        ],
                    )
                    await session.flush()

                    payment = Payment(
                        order_id=expired_order.id,
                        idempotency_key=uuid4(),
                        provider="mock",
                        status=PaymentStatus.PENDING,
                        provider_payment_id=f"mock-expiration-{suffix}",
                        payment_url="https://payments.example.test/mock/expiration",
                        amount=2000,
                        currency="EUR",
                    )
                    session.add(payment)

                    session.add_all(
                        [
                            OrderItem(
                                order_id=expired_order.id,
                                product_variant_id=expired_variant.id,
                                product_title=product.title,
                                variant_title=expired_variant.title,
                                sku=expired_variant.sku,
                                quantity=2,
                                unit_price_amount=1000,
                                unit_cost_amount=500,
                                line_total_amount=2000,
                                line_cost_amount=1000,
                                currency="EUR",
                            ),
                            OrderItem(
                                order_id=future_order.id,
                                product_variant_id=future_variant.id,
                                product_title=product.title,
                                variant_title=future_variant.title,
                                sku=future_variant.sku,
                                quantity=1,
                                unit_price_amount=1000,
                                unit_cost_amount=500,
                                line_total_amount=1000,
                                line_cost_amount=500,
                                currency="EUR",
                            ),
                            OrderItem(
                                order_id=paid_order.id,
                                product_variant_id=paid_variant.id,
                                product_title=product.title,
                                variant_title=paid_variant.title,
                                sku=paid_variant.sku,
                                quantity=3,
                                unit_price_amount=1000,
                                unit_cost_amount=500,
                                line_total_amount=3000,
                                line_cost_amount=1500,
                                currency="EUR",
                            ),
                            OrderItem(
                                order_id=expired_cash_order.id,
                                product_variant_id=expired_cash_variant.id,
                                product_title=product.title,
                                variant_title=expired_cash_variant.title,
                                sku=expired_cash_variant.sku,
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

                    expired_orders = await expire_pending_orders(
                        session=session,
                        now=now,
                        limit=10,
                    )

                    assert {order.id for order in expired_orders} == {
                        expired_order.id,
                        expired_cash_order.id,
                    }
                    assert expired_order.status is OrderStatus.EXPIRED
                    assert expired_cash_order.status is OrderStatus.EXPIRED
                    assert payment.status is PaymentStatus.CANCELED
                    assert future_order.status is OrderStatus.PENDING_PAYMENT
                    assert paid_order.status is OrderStatus.PAID
                    assert expired_variant.reserved_quantity == 0
                    assert future_variant.reserved_quantity == 1
                    assert paid_variant.reserved_quantity == 3
                    assert expired_cash_variant.reserved_quantity == 0
                    status_events = tuple(
                        (
                            await session.scalars(
                                select(OrderStatusEvent)
                                .where(
                                    OrderStatusEvent.order_id.in_(
                                        [
                                            expired_order.id,
                                            expired_cash_order.id,
                                        ],
                                    ),
                                )
                                .order_by(OrderStatusEvent.order_id),
                            )
                        ).all(),
                    )
                    assert {
                        (
                            event.order_id,
                            event.previous_status,
                            event.new_status,
                            event.actor_user_id,
                            event.source,
                            event.reason_code,
                        )
                        for event in status_events
                    } == {
                        (
                            expired_order.id,
                            OrderStatus.PENDING_REVIEW,
                            OrderStatus.EXPIRED,
                            None,
                            "system",
                            "reservation_expired",
                        ),
                        (
                            expired_cash_order.id,
                            OrderStatus.PENDING_REVIEW,
                            OrderStatus.EXPIRED,
                            None,
                            "system",
                            "reservation_expired",
                        ),
                    }
                    movements = tuple(
                        (
                            await session.scalars(
                                select(InventoryMovement)
                                .where(
                                    InventoryMovement.order_id.in_(
                                        [
                                            expired_order.id,
                                            expired_cash_order.id,
                                        ],
                                    ),
                                )
                                .order_by(InventoryMovement.order_id),
                            )
                        ).all(),
                    )
                    assert {
                        (
                            movement.movement_type,
                            movement.stock_quantity_delta,
                            movement.reserved_quantity_delta,
                            movement.reason,
                        )
                        for movement in movements
                    } == {
                        (
                            InventoryMovementType.RESERVATION_RELEASED,
                            0,
                            -2,
                            "Order reservation expired",
                        ),
                        (
                            InventoryMovementType.RESERVATION_RELEASED,
                            0,
                            -1,
                            "Order reservation expired",
                        ),
                    }

                    second_run = await expire_pending_orders(
                        session=session,
                        now=now,
                        limit=10,
                    )
                    assert second_run == ()

                    variants = tuple(
                        (
                            await session.scalars(
                                select(ProductVariant)
                                .where(
                                    ProductVariant.id.in_(
                                        [
                                            expired_variant.id,
                                            future_variant.id,
                                            paid_variant.id,
                                            expired_cash_variant.id,
                                        ],
                                    ),
                                )
                                .order_by(ProductVariant.sku),
                            )
                        ).all(),
                    )
                    assert {
                        variant.sku: variant.reserved_quantity for variant in variants
                    } == {
                        expired_variant.sku: 0,
                        future_variant.sku: 1,
                        paid_variant.sku: 3,
                        expired_cash_variant.sku: 0,
                    }
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
