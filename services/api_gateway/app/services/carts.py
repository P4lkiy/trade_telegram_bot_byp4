from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.cart import Cart, CartItem
from app.db.models.product import Product, ProductImage, ProductVariant


class CartItemUnavailableError(ValueError):
    pass


class CartItemQuantityError(ValueError):
    pass


@dataclass(frozen=True)
class CartItemMutation:
    cart: Cart | None
    item: CartItem | None


async def get_cart_by_user_id(
    session: AsyncSession,
    user_id: UUID,
    for_update: bool = False,
) -> Cart | None:
    statement = select(Cart).where(Cart.user_id == user_id)

    if for_update:
        statement = statement.with_for_update()

    return (await session.scalars(statement)).one_or_none()


async def get_or_create_cart(
    session: AsyncSession,
    user_id: UUID,
    for_update: bool = False,
) -> Cart:
    statement = (
        insert(Cart)
        .values(user_id=user_id)
        .on_conflict_do_nothing(
            index_elements=[Cart.user_id],
        )
        .returning(Cart)
    )
    result = await session.execute(statement)
    created_cart = result.scalar_one_or_none()

    if created_cart is not None:
        return created_cart

    cart = await get_cart_by_user_id(
        session=session,
        user_id=user_id,
        for_update=for_update,
    )

    if cart is None:
        raise RuntimeError("Cart was not created")

    return cart


async def set_cart_item_quantity(
    session: AsyncSession,
    user_id: UUID,
    product_variant_id: UUID,
    quantity: int,
) -> CartItemMutation:
    if quantity < 0:
        raise ValueError("quantity must not be negative")

    if quantity == 0:
        return await remove_cart_item(
            session=session,
            user_id=user_id,
            product_variant_id=product_variant_id,
        )

    cart = await get_or_create_cart(
        session=session,
        user_id=user_id,
        for_update=True,
    )

    variant_statement = (
        select(ProductVariant)
        .join(
            Product,
            Product.id == ProductVariant.product_id,
        )
        .where(
            ProductVariant.id == product_variant_id,
            ProductVariant.is_active.is_(True),
            Product.is_active.is_(True),
        )
        .with_for_update()
    )
    variant = (await session.scalars(variant_statement)).one_or_none()

    if variant is None:
        raise CartItemUnavailableError(
            "Product variant is unavailable",
        )

    available_quantity = variant.stock_quantity - variant.reserved_quantity

    if quantity > available_quantity:
        raise CartItemQuantityError(
            "Requested quantity exceeds available stock",
        )

    item_statement = (
        select(CartItem)
        .where(
            CartItem.cart_id == cart.id,
            CartItem.product_variant_id == product_variant_id,
        )
        .with_for_update()
    )
    item = (await session.scalars(item_statement)).one_or_none()

    if item is None:
        item = CartItem(
            cart_id=cart.id,
            product_variant_id=product_variant_id,
            quantity=quantity,
        )
        session.add(item)
    else:
        item.quantity = quantity

    await session.flush()

    return CartItemMutation(
        cart=cart,
        item=item,
    )


async def remove_cart_item(
    session: AsyncSession,
    user_id: UUID,
    product_variant_id: UUID,
) -> CartItemMutation:
    cart = await get_cart_by_user_id(
        session=session,
        user_id=user_id,
        for_update=True,
    )

    if cart is None:
        return CartItemMutation(
            cart=None,
            item=None,
        )

    item_statement = (
        select(CartItem)
        .where(
            CartItem.cart_id == cart.id,
            CartItem.product_variant_id == product_variant_id,
        )
        .with_for_update()
    )
    item = (await session.scalars(item_statement)).one_or_none()

    if item is None:
        return CartItemMutation(
            cart=cart,
            item=None,
        )

    await session.delete(item)
    await session.flush()

    return CartItemMutation(
        cart=cart,
        item=None,
    )


async def clear_cart(
    session: AsyncSession,
    user_id: UUID,
) -> bool:
    cart = await get_cart_by_user_id(
        session=session,
        user_id=user_id,
        for_update=True,
    )

    if cart is None:
        return False

    statement = delete(CartItem).where(CartItem.cart_id == cart.id)
    result = await session.execute(statement)

    await session.flush()

    return result.rowcount > 0


@dataclass(frozen=True)
class CartItemDetails:
    product_variant_id: UUID
    product_slug: str
    product_title: str
    variant_title: str
    quantity: int
    price_amount: int
    currency: str
    line_total_amount: int
    available_quantity: int
    is_available: bool
    image_url: str | None


@dataclass(frozen=True)
class CartContents:
    cart_id: UUID | None
    items: tuple[CartItemDetails, ...]


async def get_cart_contents(
    session: AsyncSession,
    user_id: UUID,
) -> CartContents:
    cart = await get_cart_by_user_id(
        session=session,
        user_id=user_id,
    )

    if cart is None:
        return CartContents(
            cart_id=None,
            items=(),
        )

    items_statement = (
        select(CartItem, ProductVariant, Product)
        .join(
            ProductVariant,
            ProductVariant.id == CartItem.product_variant_id,
        )
        .join(
            Product,
            Product.id == ProductVariant.product_id,
        )
        .where(CartItem.cart_id == cart.id)
        .order_by(
            CartItem.created_at,
            CartItem.id,
        )
    )
    rows = (await session.execute(items_statement)).all()

    if not rows:
        return CartContents(
            cart_id=cart.id,
            items=(),
        )

    product_ids = [product.id for _, _, product in rows]
    variant_ids = [variant.id for _, variant, _ in rows]

    product_images_statement = (
        select(ProductImage)
        .where(ProductImage.product_id.in_(product_ids))
        .order_by(
            ProductImage.product_id,
            ProductImage.sort_order,
            ProductImage.created_at,
            ProductImage.id,
        )
    )
    product_images = (await session.scalars(product_images_statement)).all()

    variant_images_statement = (
        select(ProductImage)
        .where(ProductImage.product_variant_id.in_(variant_ids))
        .order_by(
            ProductImage.product_variant_id,
            ProductImage.sort_order,
            ProductImage.created_at,
            ProductImage.id,
        )
    )
    variant_images = (await session.scalars(variant_images_statement)).all()

    primary_product_images: dict[UUID, str] = {}
    for image in product_images:
        if image.product_id is not None:
            primary_product_images.setdefault(
                image.product_id,
                image.image_url,
            )

    primary_variant_images: dict[UUID, str] = {}
    for image in variant_images:
        if image.product_variant_id is not None:
            primary_variant_images.setdefault(
                image.product_variant_id,
                image.image_url,
            )

    return CartContents(
        cart_id=cart.id,
        items=tuple(
            CartItemDetails(
                product_variant_id=variant.id,
                product_slug=product.slug,
                product_title=product.title,
                variant_title=variant.title,
                quantity=item.quantity,
                price_amount=variant.price_amount,
                currency=variant.currency,
                line_total_amount=variant.price_amount * item.quantity,
                available_quantity=(variant.stock_quantity - variant.reserved_quantity),
                is_available=(
                    product.is_active
                    and variant.is_active
                    and (variant.stock_quantity - variant.reserved_quantity)
                    >= item.quantity
                ),
                image_url=(
                    primary_variant_images.get(variant.id)
                    or primary_product_images.get(product.id)
                ),
            )
            for item, variant, product in rows
        ),
    )
