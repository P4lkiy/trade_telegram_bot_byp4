import asyncio
from secrets import token_hex
from uuid import UUID

import pytest
from sqlalchemy import select

from app.db.models.cart import Cart, CartItem
from app.db.models.product import Product, ProductImage, ProductVariant
from app.db.session import async_session_factory, engine
from app.services.carts import (
    CartItemQuantityError,
    CartItemUnavailableError,
    clear_cart,
    set_cart_item_quantity,
    get_cart_contents,
)
from app.services.users import upsert_telegram_user


def test_cart_item_quantity_mutations() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        cart_id: UUID

        try:
            async with async_session_factory() as session:
                try:
                    user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=8_000_000_000,
                        telegram_username=f"user_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    product = Product(
                        slug=f"pod-{suffix}",
                        title="Pod device",
                        description=None,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    available_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"AVAILABLE-{suffix}",
                        title="Available",
                        price_amount=129900,
                        cost_amount=80000,
                        stock_quantity=3,
                        reserved_quantity=1,
                        is_active=True,
                    )
                    disabled_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"DISABLED-{suffix}",
                        title="Disabled",
                        price_amount=129900,
                        cost_amount=80000,
                        stock_quantity=3,
                        is_active=False,
                    )
                    session.add_all(
                        [
                            available_variant,
                            disabled_variant,
                        ],
                    )
                    await session.flush()

                    first_mutation = await set_cart_item_quantity(
                        session=session,
                        user_id=user.id,
                        product_variant_id=available_variant.id,
                        quantity=1,
                    )

                    assert first_mutation.cart is not None
                    assert first_mutation.item is not None
                    assert first_mutation.item.quantity == 1

                    cart_id = first_mutation.cart.id
                    item_id = first_mutation.item.id

                    updated_mutation = await set_cart_item_quantity(
                        session=session,
                        user_id=user.id,
                        product_variant_id=available_variant.id,
                        quantity=2,
                    )

                    assert updated_mutation.cart is not None
                    assert updated_mutation.item is not None
                    assert updated_mutation.cart.id == cart_id
                    assert updated_mutation.item.id == item_id
                    assert updated_mutation.item.quantity == 2

                    cart_items = (
                        await session.scalars(
                            select(CartItem).where(
                                CartItem.cart_id == cart_id,
                            ),
                        )
                    ).all()
                    assert len(cart_items) == 1

                    removed_mutation = await set_cart_item_quantity(
                        session=session,
                        user_id=user.id,
                        product_variant_id=available_variant.id,
                        quantity=0,
                    )

                    assert removed_mutation.cart is not None
                    assert removed_mutation.item is None
                    assert (await session.get(CartItem, item_id)) is None

                    await set_cart_item_quantity(
                        session=session,
                        user_id=user.id,
                        product_variant_id=available_variant.id,
                        quantity=2,
                    )

                    assert (
                        await clear_cart(
                            session=session,
                            user_id=user.id,
                        )
                        is True
                    )
                    assert (
                        await clear_cart(
                            session=session,
                            user_id=user.id,
                        )
                        is False
                    )
                    assert (await session.get(Cart, cart_id)) is not None

                    with pytest.raises(CartItemQuantityError):
                        await set_cart_item_quantity(
                            session=session,
                            user_id=user.id,
                            product_variant_id=available_variant.id,
                            quantity=3,
                        )

                    with pytest.raises(CartItemUnavailableError):
                        await set_cart_item_quantity(
                            session=session,
                            user_id=user.id,
                            product_variant_id=disabled_variant.id,
                            quantity=1,
                        )

                    with pytest.raises(
                        ValueError,
                        match="quantity must not be negative",
                    ):
                        await set_cart_item_quantity(
                            session=session,
                            user_id=user.id,
                            product_variant_id=available_variant.id,
                            quantity=-1,
                        )
                finally:
                    await session.rollback()

            async with async_session_factory() as verification_session:
                assert await verification_session.get(Cart, cart_id) is None
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_cart_contents_uses_current_product_data() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        try:
            async with async_session_factory() as session:
                try:
                    user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=7_000_000_000,
                        telegram_username=f"cart_user_{suffix}",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )

                    empty_cart = await get_cart_contents(
                        session=session,
                        user_id=user.id,
                    )
                    assert empty_cart.cart_id is None
                    assert empty_cart.items == ()

                    product = Product(
                        slug=f"cart-product-{suffix}",
                        title="Cart product",
                        description=None,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"CART-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=129900,
                        cost_amount=80000,
                        stock_quantity=2,
                        reserved_quantity=1,
                        is_active=True,
                    )
                    session.add(variant)
                    await session.flush()

                    session.add(
                        ProductImage(
                            product_id=product.id,
                            image_url=(f"https://cdn.example.com/{suffix}/product.jpg"),
                            sort_order=0,
                        ),
                    )
                    await session.flush()

                    mutation = await set_cart_item_quantity(
                        session=session,
                        user_id=user.id,
                        product_variant_id=variant.id,
                        quantity=1,
                    )

                    contents = await get_cart_contents(
                        session=session,
                        user_id=user.id,
                    )

                    assert mutation.cart is not None
                    assert contents.cart_id == mutation.cart.id
                    assert len(contents.items) == 1

                    item = contents.items[0]
                    assert item.product_variant_id == variant.id
                    assert item.product_slug == product.slug
                    assert item.product_title == "Cart product"
                    assert item.variant_title == "Mango, 20 mg"
                    assert item.quantity == 1
                    assert item.price_amount == 129900
                    assert item.line_total_amount == 129900
                    assert item.available_quantity == 1
                    assert item.is_available is True
                    assert item.image_url == (
                        f"https://cdn.example.com/{suffix}/product.jpg"
                    )
                    assert not hasattr(item, "cost_amount")
                    assert not hasattr(item, "sku")
                    assert not hasattr(item, "stock_quantity")

                    variant.price_amount = 139900
                    variant.stock_quantity = 1
                    session.add(
                        ProductImage(
                            product_variant_id=variant.id,
                            image_url=(f"https://cdn.example.com/{suffix}/variant.jpg"),
                            sort_order=0,
                        ),
                    )
                    await session.flush()

                    updated_contents = await get_cart_contents(
                        session=session,
                        user_id=user.id,
                    )
                    updated_item = updated_contents.items[0]

                    assert updated_item.price_amount == 139900
                    assert updated_item.line_total_amount == 139900
                    assert updated_item.available_quantity == 0
                    assert updated_item.is_available is False
                    assert updated_item.image_url == (
                        f"https://cdn.example.com/{suffix}/variant.jpg"
                    )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
