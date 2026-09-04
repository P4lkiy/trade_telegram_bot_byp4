import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from uuid import uuid4

from app.db.models.delivery import Delivery, DeliveryMethod, DeliveryMethodKind
from app.db.models.order import Order, OrderItem
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.product import Product, ProductVariant
from app.db.session import async_session_factory, engine
from app.services.order_history import (
    get_customer_order_by_id,
    get_customer_orders,
)
from app.services.users import upsert_telegram_user


def test_customer_order_history_is_limited_to_the_current_user() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        now = datetime.now(UTC)

        try:
            async with async_session_factory() as session:
                try:
                    customer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=16_000_000_000 + int(suffix, 16),
                        telegram_username=f"history_customer_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    other_user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=17_000_000_000 + int(suffix, 16),
                        telegram_username=f"history_other_{suffix}",
                        first_name="Other",
                        last_name=None,
                        language_code="ru",
                    )
                    product = Product(
                        slug=f"history-product-{suffix}",
                        title="History product",
                        description=None,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"HISTORY-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=1000,
                        cost_amount=500,
                        currency="EUR",
                        stock_quantity=5,
                        is_active=True,
                    )
                    delivery_method = DeliveryMethod(
                        code=f"history-pickup-{suffix}",
                        kind=DeliveryMethodKind.PICKUP,
                        title="Store pickup",
                        description=None,
                        price_amount=0,
                        currency="EUR",
                        is_active=True,
                    )
                    session.add_all([variant, delivery_method])
                    await session.flush()

                    customer_order = Order(
                        user_id=customer.id,
                        idempotency_key=uuid4(),
                        currency="EUR",
                        items_total_amount=1000,
                        delivery_amount=0,
                        total_amount=1000,
                        reservation_expires_at=now + timedelta(minutes=15),
                    )
                    other_order = Order(
                        user_id=other_user.id,
                        idempotency_key=uuid4(),
                        currency="EUR",
                        items_total_amount=1000,
                        delivery_amount=0,
                        total_amount=1000,
                        reservation_expires_at=now + timedelta(minutes=15),
                    )
                    session.add_all([customer_order, other_order])
                    await session.flush()

                    session.add_all(
                        [
                            OrderItem(
                                order_id=customer_order.id,
                                product_variant_id=variant.id,
                                product_title=product.title,
                                variant_title=variant.title,
                                sku=variant.sku,
                                quantity=1,
                                unit_price_amount=1000,
                                unit_cost_amount=500,
                                line_total_amount=1000,
                                line_cost_amount=500,
                                currency="EUR",
                            ),
                            Delivery(
                                order_id=customer_order.id,
                                delivery_method_id=delivery_method.id,
                                method_code=delivery_method.code,
                                method_kind=delivery_method.kind,
                                method_title=delivery_method.title,
                                price_amount=0,
                                currency="EUR",
                                pickup_point_code="store-1",
                            ),
                            Delivery(
                                order_id=other_order.id,
                                delivery_method_id=delivery_method.id,
                                method_code=delivery_method.code,
                                method_kind=delivery_method.kind,
                                method_title=delivery_method.title,
                                price_amount=0,
                                currency="EUR",
                                pickup_point_code="store-2",
                            ),
                            Payment(
                                order_id=customer_order.id,
                                idempotency_key=uuid4(),
                                provider="mock",
                                status=PaymentStatus.PENDING,
                                provider_payment_id=f"mock-history-{suffix}",
                                amount=1000,
                                currency="EUR",
                                payment_url=(
                                    "https://payments.example.test/mock/history"
                                ),
                            ),
                        ],
                    )
                    await session.flush()

                    customer_orders = await get_customer_orders(
                        session=session,
                        user_id=customer.id,
                        limit=20,
                        offset=0,
                    )
                    assert [details.order.id for details in customer_orders] == [
                        customer_order.id,
                    ]
                    assert customer_orders[0].items[0].sku == variant.sku
                    assert customer_orders[0].delivery.pickup_point_code == "store-1"
                    assert customer_orders[0].payment is not None

                    customer_order_details = await get_customer_order_by_id(
                        session=session,
                        user_id=customer.id,
                        order_id=customer_order.id,
                    )
                    assert customer_order_details is not None
                    assert customer_order_details.order.id == customer_order.id

                    assert (
                        await get_customer_order_by_id(
                            session=session,
                            user_id=customer.id,
                            order_id=other_order.id,
                        )
                        is None
                    )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
