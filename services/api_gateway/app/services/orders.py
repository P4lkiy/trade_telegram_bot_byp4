from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.cart import CartItem
from app.db.models.delivery import Delivery, DeliveryMethod
from app.db.models.order import Order, OrderItem
from app.db.models.product import Product, ProductVariant
from app.services.carts import get_cart_by_user_id


class CheckoutCartEmptyError(ValueError):
    pass


class CheckoutDeliveryMethodUnavailableError(ValueError):
    pass


class CheckoutItemUnavailableError(ValueError):
    pass


class CheckoutItemQuantityError(ValueError):
    pass


class CheckoutCurrencyMismatchError(ValueError):
    pass


@dataclass(frozen=True)
class CheckoutResult:
    order: Order
    items: tuple[OrderItem, ...]
    delivery: Delivery
    is_idempotent_replay: bool


async def get_checkout_result_by_idempotency_key(
    session: AsyncSession,
    user_id: UUID,
    idempotency_key: UUID,
) -> CheckoutResult | None:
    order_statement = select(Order).where(
        Order.user_id == user_id,
        Order.idempotency_key == idempotency_key,
    )
    order = (await session.scalars(order_statement)).one_or_none()

    if order is None:
        return None

    items_statement = (
        select(OrderItem)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.created_at, OrderItem.id)
    )
    items = tuple((await session.scalars(items_statement)).all())

    delivery_statement = select(Delivery).where(Delivery.order_id == order.id)
    delivery = (await session.scalars(delivery_statement)).one_or_none()

    if delivery is None:
        raise RuntimeError("Order delivery is missing")

    return CheckoutResult(
        order=order,
        items=items,
        delivery=delivery,
        is_idempotent_replay=True,
    )


async def checkout_cart(
    session: AsyncSession,
    user_id: UUID,
    delivery_method_id: UUID,
    idempotency_key: UUID,
    reservation_ttl_seconds: int,
) -> CheckoutResult:
    if reservation_ttl_seconds <= 0:
        raise ValueError("reservation_ttl_seconds must be positive")

    existing_result = await get_checkout_result_by_idempotency_key(
        session=session,
        user_id=user_id,
        idempotency_key=idempotency_key,
    )

    if existing_result is not None:
        return existing_result

    cart = await get_cart_by_user_id(
        session=session,
        user_id=user_id,
        for_update=True,
    )

    if cart is None:
        raise CheckoutCartEmptyError("Cart is empty")

    # A concurrent checkout for the same user waits on the cart row.
    existing_result = await get_checkout_result_by_idempotency_key(
        session=session,
        user_id=user_id,
        idempotency_key=idempotency_key,
    )

    if existing_result is not None:
        return existing_result

    cart_items_statement = (
        select(CartItem)
        .where(CartItem.cart_id == cart.id)
        .order_by(CartItem.product_variant_id)
        .with_for_update()
    )
    cart_items = tuple((await session.scalars(cart_items_statement)).all())

    if not cart_items:
        raise CheckoutCartEmptyError("Cart is empty")

    variant_ids = [item.product_variant_id for item in cart_items]
    variants_statement = (
        select(ProductVariant, Product)
        .join(Product, Product.id == ProductVariant.product_id)
        .where(ProductVariant.id.in_(variant_ids))
        .order_by(ProductVariant.id)
        .with_for_update(of=(ProductVariant, Product))
    )
    variant_rows = (await session.execute(variants_statement)).all()
    variants_by_id = {
        variant.id: (variant, product) for variant, product in variant_rows
    }

    if len(variants_by_id) != len(cart_items):
        raise CheckoutItemUnavailableError("Cart contains an unavailable item")

    delivery_method_statement = (
        select(DeliveryMethod)
        .where(
            DeliveryMethod.id == delivery_method_id,
            DeliveryMethod.is_active.is_(True),
        )
        .with_for_update()
    )
    delivery_method = (await session.scalars(delivery_method_statement)).one_or_none()

    if delivery_method is None:
        raise CheckoutDeliveryMethodUnavailableError(
            "Delivery method is unavailable",
        )

    cart_rows: list[tuple[CartItem, ProductVariant, Product]] = []
    for cart_item in cart_items:
        variant, product = variants_by_id[cart_item.product_variant_id]
        available_quantity = variant.stock_quantity - variant.reserved_quantity

        if not product.is_active or not variant.is_active:
            raise CheckoutItemUnavailableError(
                "Cart contains an unavailable item",
            )

        if cart_item.quantity > available_quantity:
            raise CheckoutItemQuantityError(
                "Cart quantity exceeds available inventory",
            )

        cart_rows.append((cart_item, variant, product))

    currency = cart_rows[0][1].currency
    if (
        any(variant.currency != currency for _, variant, _ in cart_rows)
        or delivery_method.currency != currency
    ):
        raise CheckoutCurrencyMismatchError("Checkout currencies do not match")

    items_total_amount = sum(
        cart_item.quantity * variant.price_amount for cart_item, variant, _ in cart_rows
    )
    delivery_amount = delivery_method.price_amount
    reservation_expires_at = datetime.now(UTC) + timedelta(
        seconds=reservation_ttl_seconds,
    )

    order = Order(
        user_id=user_id,
        idempotency_key=idempotency_key,
        currency=currency,
        items_total_amount=items_total_amount,
        delivery_amount=delivery_amount,
        total_amount=items_total_amount + delivery_amount,
        reservation_expires_at=reservation_expires_at,
    )
    session.add(order)
    await session.flush()

    order_items = tuple(
        OrderItem(
            order_id=order.id,
            product_variant_id=variant.id,
            product_title=product.title,
            variant_title=variant.title,
            sku=variant.sku,
            quantity=cart_item.quantity,
            unit_price_amount=variant.price_amount,
            unit_cost_amount=variant.cost_amount,
            line_total_amount=variant.price_amount * cart_item.quantity,
            line_cost_amount=variant.cost_amount * cart_item.quantity,
            currency=currency,
        )
        for cart_item, variant, product in cart_rows
    )
    session.add_all(order_items)

    delivery = Delivery(
        order_id=order.id,
        delivery_method_id=delivery_method.id,
        method_code=delivery_method.code,
        method_kind=delivery_method.kind,
        method_title=delivery_method.title,
        price_amount=delivery_method.price_amount,
        currency=delivery_method.currency,
    )
    session.add(delivery)

    for cart_item, variant, _ in cart_rows:
        variant.reserved_quantity += cart_item.quantity
        await session.delete(cart_item)

    await session.flush()

    return CheckoutResult(
        order=order,
        items=order_items,
        delivery=delivery,
        is_idempotent_replay=False,
    )
