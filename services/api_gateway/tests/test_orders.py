import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_hex
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError

from app.db.models.delivery import DeliveryMethod, DeliveryMethodKind, DeliveryStatus
from app.db.models.inventory import InventoryMovement, InventoryMovementType
from app.db.models.order import Order, OrderStatus
from app.db.models.product import Product, ProductVariant
from app.db.models.status_event import DeliveryStatusEvent, OrderStatusEvent
from app.db.session import async_session_factory, engine
from app.security.delivery_pii import decrypt_delivery_pii
from app.services.carts import get_cart_contents, set_cart_item_quantity
from app.services.orders import (
    CheckoutCartEmptyError,
    CheckoutDeliveryDetails,
    CheckoutItemQuantityError,
    checkout_cart,
)
from app.services.users import upsert_telegram_user


def test_checkout_creates_order_reserves_inventory_and_is_idempotent() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        try:
            async with async_session_factory() as session:
                try:
                    user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=9_000_000_000 + int(suffix, 16),
                        telegram_username=f"checkout_user_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    first_product = Product(
                        slug=f"first-product-{suffix}",
                        title="First product",
                        description=None,
                        is_active=True,
                    )
                    second_product = Product(
                        slug=f"second-product-{suffix}",
                        title="Second product",
                        description=None,
                        is_active=True,
                    )
                    session.add_all([first_product, second_product])
                    await session.flush()

                    first_variant = ProductVariant(
                        product_id=first_product.id,
                        sku=f"FIRST-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=129900,
                        cost_amount=80000,
                        currency="EUR",
                        stock_quantity=5,
                        reserved_quantity=1,
                        is_active=True,
                    )
                    second_variant = ProductVariant(
                        product_id=second_product.id,
                        sku=f"SECOND-{suffix}",
                        title="Berry, 20 mg",
                        price_amount=99900,
                        cost_amount=60000,
                        currency="EUR",
                        stock_quantity=3,
                        reserved_quantity=0,
                        is_active=True,
                    )
                    delivery_method = DeliveryMethod(
                        code=f"pickup-{suffix}",
                        kind=DeliveryMethodKind.PICKUP,
                        title="Store pickup",
                        description=None,
                        price_amount=2500,
                        currency="EUR",
                        is_active=True,
                    )
                    session.add_all(
                        [first_variant, second_variant, delivery_method],
                    )
                    await session.flush()

                    await set_cart_item_quantity(
                        session=session,
                        user_id=user.id,
                        product_variant_id=first_variant.id,
                        quantity=2,
                    )
                    await set_cart_item_quantity(
                        session=session,
                        user_id=user.id,
                        product_variant_id=second_variant.id,
                        quantity=3,
                    )

                    before_checkout = datetime.now(UTC)
                    idempotency_key = uuid4()
                    result = await checkout_cart(
                        session=session,
                        user_id=user.id,
                        delivery_method_id=delivery_method.id,
                        idempotency_key=idempotency_key,
                        reservation_ttl_seconds=900,
                        delivery_details=CheckoutDeliveryDetails(
                            pickup_point_code="store-1",
                        ),
                        delivery_pii_encryption_key=None,
                    )

                    assert result.is_idempotent_replay is False
                    assert result.order.status is OrderStatus.PENDING_REVIEW
                    assert result.order.currency == "EUR"
                    assert result.order.items_total_amount == 559500
                    assert result.order.delivery_amount == 2500
                    assert result.order.total_amount == 562000
                    assert result.order.reservation_expires_at >= (
                        before_checkout + timedelta(seconds=899)
                    )
                    assert result.order.reservation_expires_at <= (
                        datetime.now(UTC) + timedelta(seconds=901)
                    )

                    assert {(item.sku, item.quantity) for item in result.items} == {
                        (first_variant.sku, 2),
                        (second_variant.sku, 3),
                    }
                    assert {
                        (item.line_total_amount, item.line_cost_amount)
                        for item in result.items
                    } == {
                        (259800, 160000),
                        (299700, 180000),
                    }
                    assert result.delivery.order_id == result.order.id
                    assert result.delivery.delivery_method_id == delivery_method.id
                    assert result.delivery.method_code == delivery_method.code
                    assert result.delivery.price_amount == 2500
                    assert result.delivery.pickup_point_code == "store-1"
                    assert result.delivery.recipient_name_encrypted is None

                    assert first_variant.reserved_quantity == 3
                    assert second_variant.reserved_quantity == 3
                    movements = tuple(
                        (
                            await session.scalars(
                                select(InventoryMovement)
                                .where(InventoryMovement.order_id == result.order.id)
                                .order_by(InventoryMovement.product_variant_id),
                            )
                        ).all(),
                    )
                    assert {
                        (
                            movement.movement_type,
                            movement.stock_quantity_delta,
                            movement.reserved_quantity_delta,
                            movement.stock_quantity_after,
                            movement.reserved_quantity_after,
                            movement.actor_user_id,
                        )
                        for movement in movements
                    } == {
                        (InventoryMovementType.RESERVED, 0, 2, 5, 3, user.id),
                        (InventoryMovementType.RESERVED, 0, 3, 3, 3, user.id),
                    }

                    cart_contents = await get_cart_contents(
                        session=session,
                        user_id=user.id,
                    )
                    assert cart_contents.items == ()

                    replay_result = await checkout_cart(
                        session=session,
                        user_id=user.id,
                        delivery_method_id=delivery_method.id,
                        idempotency_key=idempotency_key,
                        reservation_ttl_seconds=900,
                        delivery_details=CheckoutDeliveryDetails(
                            pickup_point_code="store-1",
                        ),
                        delivery_pii_encryption_key=None,
                    )
                    assert replay_result.is_idempotent_replay is True
                    assert replay_result.order.id == result.order.id
                    assert first_variant.reserved_quantity == 3
                    assert second_variant.reserved_quantity == 3
                    assert (
                        len(
                            (
                                await session.scalars(
                                    select(InventoryMovement).where(
                                        InventoryMovement.order_id == result.order.id,
                                    ),
                                )
                            ).all(),
                        )
                        == 2
                    )

                    orders = (
                        await session.scalars(
                            select(Order).where(Order.user_id == user.id),
                        )
                    ).all()
                    assert len(orders) == 1
                    order_events = tuple(
                        (
                            await session.scalars(
                                select(OrderStatusEvent).where(
                                    OrderStatusEvent.order_id == result.order.id,
                                ),
                            )
                        ).all(),
                    )
                    delivery_events = tuple(
                        (
                            await session.scalars(
                                select(DeliveryStatusEvent).where(
                                    DeliveryStatusEvent.delivery_id
                                    == result.delivery.id,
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
                        )
                        for event in order_events
                    ] == [
                        (
                            None,
                            OrderStatus.PENDING_REVIEW,
                            user.id,
                            "checkout",
                            "order_created",
                        ),
                    ]
                    with pytest.raises(DBAPIError):
                        await session.execute(
                            update(OrderStatusEvent)
                            .where(OrderStatusEvent.id == order_events[0].id)
                            .values(reason_code="changed"),
                        )
                    assert [
                        (
                            event.previous_status,
                            event.new_status,
                            event.actor_user_id,
                            event.source,
                            event.reason_code,
                        )
                        for event in delivery_events
                    ] == [
                        (
                            None,
                            DeliveryStatus.PENDING,
                            user.id,
                            "checkout",
                            "delivery_created",
                        ),
                    ]
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_checkout_rechecks_current_available_quantity() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        try:
            async with async_session_factory() as session:
                try:
                    user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=9_500_000_000 + int(suffix, 16),
                        telegram_username=f"inventory_user_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    product = Product(
                        slug=f"inventory-product-{suffix}",
                        title="Inventory product",
                        description=None,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"INVENTORY-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=129900,
                        cost_amount=80000,
                        stock_quantity=5,
                        reserved_quantity=1,
                        is_active=True,
                    )
                    delivery_method = DeliveryMethod(
                        code=f"pickup-inventory-{suffix}",
                        kind=DeliveryMethodKind.PICKUP,
                        title="Store pickup",
                        description=None,
                        price_amount=0,
                        currency="EUR",
                        is_active=True,
                    )
                    session.add_all([variant, delivery_method])
                    await session.flush()

                    await set_cart_item_quantity(
                        session=session,
                        user_id=user.id,
                        product_variant_id=variant.id,
                        quantity=4,
                    )

                    variant.reserved_quantity = 2
                    await session.flush()

                    with pytest.raises(CheckoutItemQuantityError):
                        await checkout_cart(
                            session=session,
                            user_id=user.id,
                            delivery_method_id=delivery_method.id,
                            idempotency_key=uuid4(),
                            reservation_ttl_seconds=900,
                            delivery_details=CheckoutDeliveryDetails(
                                pickup_point_code="store-1",
                            ),
                            delivery_pii_encryption_key=None,
                        )

                    assert (
                        await session.scalars(
                            select(Order).where(Order.user_id == user.id),
                        )
                    ).all() == []
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_checkout_rejects_an_empty_cart() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        try:
            async with async_session_factory() as session:
                try:
                    user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=9_800_000_000 + int(suffix, 16),
                        telegram_username=f"empty_cart_user_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )

                    with pytest.raises(CheckoutCartEmptyError):
                        await checkout_cart(
                            session=session,
                            user_id=user.id,
                            delivery_method_id=uuid4(),
                            idempotency_key=uuid4(),
                            reservation_ttl_seconds=900,
                            delivery_details=CheckoutDeliveryDetails(),
                            delivery_pii_encryption_key=None,
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_checkout_encrypts_recipient_details_for_courier_delivery() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        encryption_key = Fernet.generate_key().decode()
        recipient_name = "Customer Name"
        recipient_phone = "+49123456789"
        address = "Example street 1"

        try:
            async with async_session_factory() as session:
                try:
                    user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=9_900_000_000 + int(suffix, 16),
                        telegram_username=f"courier_user_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    product = Product(
                        slug=f"courier-product-{suffix}",
                        title="Courier product",
                        description=None,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"COURIER-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=129900,
                        cost_amount=80000,
                        stock_quantity=2,
                        is_active=True,
                    )
                    delivery_method = DeliveryMethod(
                        code=f"courier-{suffix}",
                        kind=DeliveryMethodKind.COURIER,
                        title="Courier delivery",
                        description=None,
                        price_amount=1500,
                        currency="EUR",
                        is_active=True,
                    )
                    session.add_all([variant, delivery_method])
                    await session.flush()

                    await set_cart_item_quantity(
                        session=session,
                        user_id=user.id,
                        product_variant_id=variant.id,
                        quantity=1,
                    )

                    result = await checkout_cart(
                        session=session,
                        user_id=user.id,
                        delivery_method_id=delivery_method.id,
                        idempotency_key=uuid4(),
                        reservation_ttl_seconds=900,
                        delivery_details=CheckoutDeliveryDetails(
                            recipient_name=recipient_name,
                            recipient_phone=recipient_phone,
                            address=address,
                        ),
                        delivery_pii_encryption_key=encryption_key,
                    )

                    assert result.delivery.pickup_point_code is None
                    assert result.delivery.recipient_name_encrypted != recipient_name
                    assert result.delivery.recipient_phone_encrypted != recipient_phone
                    assert result.delivery.address_encrypted != address
                    assert (
                        decrypt_delivery_pii(
                            encrypted_value=result.delivery.recipient_name_encrypted,
                            encryption_key=encryption_key,
                        )
                        == recipient_name
                    )
                    assert (
                        decrypt_delivery_pii(
                            encrypted_value=result.delivery.recipient_phone_encrypted,
                            encryption_key=encryption_key,
                        )
                        == recipient_phone
                    )
                    assert (
                        decrypt_delivery_pii(
                            encrypted_value=result.delivery.address_encrypted,
                            encryption_key=encryption_key,
                        )
                        == address
                    )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
