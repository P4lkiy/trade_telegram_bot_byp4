import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.db.models.delivery import (
    Delivery,
    DeliveryMethod,
    DeliveryMethodKind,
    DeliveryStatus,
)
from app.db.models.order import Order, OrderItem, OrderPaymentMethod, OrderStatus
from app.db.models.product import Product, ProductVariant
from app.db.models.status_event import DeliveryStatusEvent, OrderStatusEvent
from app.db.session import async_session_factory, engine
from app.services.order_fulfillment import (
    DeliveryTransitionUnavailableError,
    get_admin_order_details,
    update_delivery_status,
)
from app.services.status_events import get_order_status_history
from app.services.users import upsert_telegram_user


def test_paid_courier_order_moves_through_delivery_lifecycle() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        now = datetime.now(UTC)

        try:
            async with async_session_factory() as session:
                try:
                    customer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=18_000_000_000 + int(suffix, 16),
                        telegram_username=f"fulfillment_customer_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    admin = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=19_000_000_000 + int(suffix, 16),
                        telegram_username=f"fulfillment_admin_{suffix}",
                        first_name="Admin",
                        last_name=None,
                        language_code="ru",
                    )
                    product = Product(
                        slug=f"fulfillment-product-{suffix}",
                        title="Fulfillment product",
                        description=None,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"FULFILLMENT-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=1000,
                        cost_amount=500,
                        currency="EUR",
                        stock_quantity=4,
                        reserved_quantity=0,
                        is_active=True,
                    )
                    delivery_method = DeliveryMethod(
                        code=f"courier-{suffix}",
                        kind=DeliveryMethodKind.COURIER,
                        title="Courier delivery",
                        description=None,
                        price_amount=2500,
                        currency="EUR",
                        is_active=True,
                    )
                    session.add_all([variant, delivery_method])
                    await session.flush()

                    order = Order(
                        user_id=customer.id,
                        idempotency_key=uuid4(),
                        status=OrderStatus.PAID,
                        payment_method=OrderPaymentMethod.CASH,
                        currency="EUR",
                        items_total_amount=1000,
                        delivery_amount=2500,
                        total_amount=3500,
                        reservation_expires_at=now + timedelta(hours=1),
                    )
                    session.add(order)
                    await session.flush()
                    session.add_all(
                        [
                            OrderItem(
                                order_id=order.id,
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
                                order_id=order.id,
                                delivery_method_id=delivery_method.id,
                                method_code=delivery_method.code,
                                method_kind=delivery_method.kind,
                                method_title=delivery_method.title,
                                price_amount=2500,
                                currency="EUR",
                                recipient_name_encrypted="encrypted-name",
                                recipient_phone_encrypted="encrypted-phone",
                                address_encrypted="encrypted-address",
                            ),
                        ],
                    )
                    await session.flush()

                    details = await get_admin_order_details(
                        session=session,
                        order_id=order.id,
                    )
                    assert details.order.id == order.id
                    assert details.items[0].sku == variant.sku
                    assert details.delivery.status is DeliveryStatus.PENDING

                    ready = await update_delivery_status(
                        session=session,
                        order_id=order.id,
                        delivery_status=DeliveryStatus.READY,
                        tracking_number=None,
                        updated_by_user_id=admin.id,
                        now=now,
                    )
                    assert ready.is_idempotent_replay is False
                    assert ready.status_changed is True
                    assert ready.delivery.status is DeliveryStatus.READY
                    assert order.status is OrderStatus.PAID

                    shipped = await update_delivery_status(
                        session=session,
                        order_id=order.id,
                        delivery_status=DeliveryStatus.SHIPPED,
                        tracking_number="TRACK-123",
                        updated_by_user_id=admin.id,
                        now=now + timedelta(minutes=1),
                    )
                    assert shipped.status_changed is True
                    assert shipped.delivery.status is DeliveryStatus.SHIPPED
                    assert shipped.delivery.tracking_number == "TRACK-123"
                    assert shipped.delivery.shipped_at == now + timedelta(minutes=1)

                    tracking_updated = await update_delivery_status(
                        session=session,
                        order_id=order.id,
                        delivery_status=DeliveryStatus.SHIPPED,
                        tracking_number="TRACK-456",
                        updated_by_user_id=admin.id,
                        now=now + timedelta(minutes=1, seconds=30),
                    )
                    assert tracking_updated.is_idempotent_replay is False
                    assert tracking_updated.status_changed is False
                    assert tracking_updated.delivery.tracking_number == "TRACK-456"
                    assert tracking_updated.delivery.shipped_at == now + timedelta(
                        minutes=1,
                    )

                    delivered = await update_delivery_status(
                        session=session,
                        order_id=order.id,
                        delivery_status=DeliveryStatus.DELIVERED,
                        tracking_number=None,
                        updated_by_user_id=admin.id,
                        now=now + timedelta(minutes=2),
                    )
                    assert delivered.status_changed is True
                    assert delivered.delivery.status is DeliveryStatus.DELIVERED
                    assert delivered.delivery.delivered_at == now + timedelta(minutes=2)
                    assert delivered.delivery.updated_by_user_id == admin.id
                    assert delivered.order.status is OrderStatus.FULFILLED

                    replay = await update_delivery_status(
                        session=session,
                        order_id=order.id,
                        delivery_status=DeliveryStatus.DELIVERED,
                        tracking_number=None,
                        updated_by_user_id=admin.id,
                        now=now + timedelta(minutes=3),
                    )
                    assert replay.is_idempotent_replay is True
                    assert replay.status_changed is False
                    assert replay.delivery.delivered_at == now + timedelta(minutes=2)

                    with pytest.raises(DeliveryTransitionUnavailableError):
                        await update_delivery_status(
                            session=session,
                            order_id=order.id,
                            delivery_status=DeliveryStatus.SHIPPED,
                            tracking_number=None,
                            updated_by_user_id=admin.id,
                            now=now + timedelta(minutes=4),
                        )

                    order_events = tuple(
                        (
                            await session.scalars(
                                select(OrderStatusEvent).where(
                                    OrderStatusEvent.order_id == order.id,
                                ),
                            )
                        ).all(),
                    )
                    delivery_events = tuple(
                        (
                            await session.scalars(
                                select(DeliveryStatusEvent)
                                .where(
                                    DeliveryStatusEvent.delivery_id
                                    == details.delivery.id,
                                )
                                .order_by(DeliveryStatusEvent.created_at),
                            )
                        ).all(),
                    )
                    assert [
                        (event.previous_status, event.new_status, event.reason_code)
                        for event in order_events
                    ] == [
                        (
                            OrderStatus.PAID,
                            OrderStatus.FULFILLED,
                            "delivery_delivered",
                        ),
                    ]
                    history = await get_order_status_history(
                        session=session,
                        order_id=order.id,
                    )
                    assert history is not None
                    assert history.order_events == order_events
                    assert history.delivery_events == delivery_events
                    assert [
                        (
                            event.previous_status,
                            event.new_status,
                            event.reason_code,
                            event.tracking_number,
                            event.actor_user_id,
                        )
                        for event in delivery_events
                    ] == [
                        (
                            DeliveryStatus.PENDING,
                            DeliveryStatus.READY,
                            "delivery_ready",
                            None,
                            admin.id,
                        ),
                        (
                            DeliveryStatus.READY,
                            DeliveryStatus.SHIPPED,
                            "delivery_shipped",
                            "TRACK-123",
                            admin.id,
                        ),
                        (
                            DeliveryStatus.SHIPPED,
                            DeliveryStatus.SHIPPED,
                            "tracking_number_updated",
                            "TRACK-456",
                            admin.id,
                        ),
                        (
                            DeliveryStatus.SHIPPED,
                            DeliveryStatus.DELIVERED,
                            "delivery_delivered",
                            "TRACK-456",
                            admin.id,
                        ),
                    ]
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
