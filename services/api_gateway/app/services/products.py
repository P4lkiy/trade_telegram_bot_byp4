from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.inventory import InventoryMovementType
from app.db.models.product import Product, ProductImage, ProductVariant
from app.services.inventory import apply_inventory_movement


@dataclass(frozen=True)
class NewProductImage:
    image_url: str
    sort_order: int = 0


@dataclass(frozen=True)
class NewProduct:
    slug: str
    title: str
    description: str | None
    images: tuple[NewProductImage, ...]
    sort_order: int = 0
    is_active: bool = True


@dataclass(frozen=True)
class NewProductVariant:
    sku: str
    title: str
    price_amount: int
    cost_amount: int
    stock_quantity: int
    images: tuple[NewProductImage, ...]
    currency: str = "EUR"
    is_active: bool = True


@dataclass(frozen=True)
class CreatedProduct:
    product: Product
    variant: ProductVariant
    product_images: tuple[ProductImage, ...]
    variant_images: tuple[ProductImage, ...]


@dataclass(frozen=True)
class CreatedStandaloneProduct:
    product: Product
    product_images: tuple[ProductImage, ...]


async def create_product(
    session: AsyncSession,
    product_data: NewProduct,
) -> CreatedStandaloneProduct:
    if not product_data.images:
        raise ValueError("product must have at least one image")

    product = Product(
        slug=product_data.slug,
        title=product_data.title,
        description=product_data.description,
        sort_order=product_data.sort_order,
        is_active=product_data.is_active,
    )
    session.add(product)
    await session.flush()

    product_images = tuple(
        ProductImage(
            product_id=product.id,
            image_url=image_data.image_url,
            sort_order=image_data.sort_order,
        )
        for image_data in product_data.images
    )
    session.add_all(product_images)
    await session.flush()

    return CreatedStandaloneProduct(
        product=product,
        product_images=product_images,
    )


async def create_product_with_variant(
    session: AsyncSession,
    product_data: NewProduct,
    variant_data: NewProductVariant,
    actor_user_id: UUID | None = None,
) -> CreatedProduct:
    if not product_data.images:
        raise ValueError("product must have at least one image")

    if not variant_data.images:
        raise ValueError("product variant must have at least one image")

    product = Product(
        slug=product_data.slug,
        title=product_data.title,
        description=product_data.description,
        sort_order=product_data.sort_order,
        is_active=product_data.is_active,
    )
    session.add(product)
    await session.flush()

    product_images = tuple(
        ProductImage(
            product_id=product.id,
            image_url=image_data.image_url,
            sort_order=image_data.sort_order,
        )
        for image_data in product_data.images
    )
    session.add_all(product_images)
    await session.flush()

    variant = ProductVariant(
        product_id=product.id,
        sku=variant_data.sku,
        title=variant_data.title,
        price_amount=variant_data.price_amount,
        cost_amount=variant_data.cost_amount,
        currency=variant_data.currency,
        stock_quantity=0,
        is_active=variant_data.is_active,
    )
    session.add(variant)
    await session.flush()

    if variant_data.stock_quantity:
        apply_inventory_movement(
            session=session,
            product_variant=variant,
            movement_type=InventoryMovementType.INITIAL_STOCK,
            stock_quantity_delta=variant_data.stock_quantity,
            reserved_quantity_delta=0,
            actor_user_id=actor_user_id,
            reason="Initial stock for new product variant",
        )

    variant_images = tuple(
        ProductImage(
            product_variant_id=variant.id,
            image_url=image_data.image_url,
            sort_order=image_data.sort_order,
        )
        for image_data in variant_data.images
    )
    session.add_all(variant_images)
    await session.flush()

    return CreatedProduct(
        product=product,
        variant=variant,
        product_images=product_images,
        variant_images=variant_images,
    )


@dataclass(frozen=True)
class AdminProductImage:
    id: UUID
    image_url: str
    sort_order: int


@dataclass(frozen=True)
class AdminProductVariant:
    id: UUID
    product_id: UUID
    sku: str
    title: str
    price_amount: int
    cost_amount: int
    currency: str
    stock_quantity: int
    reserved_quantity: int
    available_quantity: int
    is_active: bool
    images: tuple[AdminProductImage, ...]


@dataclass(frozen=True)
class AdminProduct:
    id: UUID
    slug: str
    title: str
    description: str | None
    sort_order: int
    is_active: bool
    images: tuple[AdminProductImage, ...]
    variants: tuple[AdminProductVariant, ...]


async def list_admin_products(
    session: AsyncSession,
    limit: int,
    offset: int,
    recent_first: bool = False,
    is_active: bool | None = None,
    search: str | None = None,
) -> tuple[AdminProduct, ...]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")

    if offset < 0:
        raise ValueError("offset must not be negative")

    statement = select(Product)
    if is_active is not None:
        statement = statement.where(Product.is_active.is_(is_active))
    if search:
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        statement = statement.where(Product.title.ilike(f"%{escaped}%", escape="\\"))
    if recent_first:
        statement = statement.order_by(Product.created_at.desc(), Product.id.desc())
    else:
        statement = statement.order_by(
            Product.sort_order,
            Product.title,
            Product.id,
        )
    statement = statement.limit(limit).offset(offset)
    products = (await session.scalars(statement)).all()

    return await build_admin_products(
        session=session,
        products=products,
    )


async def get_admin_product_by_id(
    session: AsyncSession,
    product_id: UUID,
) -> AdminProduct | None:
    statement = select(Product).where(Product.id == product_id)
    product = (await session.scalars(statement)).one_or_none()

    if product is None:
        return None

    products = await build_admin_products(
        session=session,
        products=(product,),
    )

    return products[0] if products else None


async def get_admin_product_variant_by_id(
    session: AsyncSession,
    product_variant_id: UUID,
) -> AdminProductVariant | None:
    variant = await session.get(ProductVariant, product_variant_id)
    if variant is None:
        return None

    images_statement = (
        select(ProductImage)
        .where(ProductImage.product_variant_id == variant.id)
        .order_by(
            ProductImage.sort_order,
            ProductImage.created_at,
            ProductImage.id,
        )
    )
    images = tuple(
        AdminProductImage(
            id=image.id,
            image_url=image.image_url,
            sort_order=image.sort_order,
        )
        for image in (await session.scalars(images_statement)).all()
    )
    return AdminProductVariant(
        id=variant.id,
        product_id=variant.product_id,
        sku=variant.sku,
        title=variant.title,
        price_amount=variant.price_amount,
        cost_amount=variant.cost_amount,
        currency=variant.currency,
        stock_quantity=variant.stock_quantity,
        reserved_quantity=variant.reserved_quantity,
        available_quantity=variant.stock_quantity - variant.reserved_quantity,
        is_active=variant.is_active,
        images=images,
    )


async def build_admin_products(
    session: AsyncSession,
    products: Sequence[Product],
) -> tuple[AdminProduct, ...]:
    if not products:
        return ()

    product_ids = [product.id for product in products]

    variants_statement = (
        select(ProductVariant)
        .where(ProductVariant.product_id.in_(product_ids))
        .order_by(
            ProductVariant.product_id,
            ProductVariant.title,
            ProductVariant.sku,
        )
    )
    variants = (await session.scalars(variants_statement)).all()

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

    variant_ids = [variant.id for variant in variants]
    variant_images: Sequence[ProductImage] = ()

    if variant_ids:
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

    product_images_by_product: dict[UUID, list[AdminProductImage]] = defaultdict(list)
    for image in product_images:
        if image.product_id is not None:
            product_images_by_product[image.product_id].append(
                AdminProductImage(
                    id=image.id,
                    image_url=image.image_url,
                    sort_order=image.sort_order,
                ),
            )

    variant_images_by_variant: dict[UUID, list[AdminProductImage]] = defaultdict(list)
    for image in variant_images:
        if image.product_variant_id is not None:
            variant_images_by_variant[image.product_variant_id].append(
                AdminProductImage(
                    id=image.id,
                    image_url=image.image_url,
                    sort_order=image.sort_order,
                ),
            )

    variants_by_product: dict[UUID, list[AdminProductVariant]] = defaultdict(list)
    for variant in variants:
        variants_by_product[variant.product_id].append(
            AdminProductVariant(
                id=variant.id,
                product_id=variant.product_id,
                sku=variant.sku,
                title=variant.title,
                price_amount=variant.price_amount,
                cost_amount=variant.cost_amount,
                currency=variant.currency,
                stock_quantity=variant.stock_quantity,
                reserved_quantity=variant.reserved_quantity,
                available_quantity=(variant.stock_quantity - variant.reserved_quantity),
                is_active=variant.is_active,
                images=tuple(variant_images_by_variant[variant.id]),
            ),
        )

    return tuple(
        AdminProduct(
            id=product.id,
            slug=product.slug,
            title=product.title,
            description=product.description,
            sort_order=product.sort_order,
            is_active=product.is_active,
            images=tuple(product_images_by_product[product.id]),
            variants=tuple(variants_by_product[product.id]),
        )
        for product in products
    )


@dataclass(frozen=True)
class ProductUpdate:
    slug: str | None = None
    title: str | None = None
    description: str | None = None
    description_is_set: bool = False
    sort_order: int | None = None
    is_active: bool | None = None


async def update_product(
    session: AsyncSession,
    product_id: UUID,
    product_update: ProductUpdate,
) -> Product | None:
    product = await session.get(Product, product_id)

    if product is None:
        return None

    if product_update.slug is not None:
        product.slug = product_update.slug

    if product_update.title is not None:
        product.title = product_update.title

    if product_update.description_is_set:
        product.description = product_update.description

    if product_update.sort_order is not None:
        product.sort_order = product_update.sort_order

    if product_update.is_active is not None:
        product.is_active = product_update.is_active

    await session.flush()

    return product


async def archive_product(
    session: AsyncSession,
    product_id: UUID,
) -> Product | None:
    product_statement = (
        select(Product).where(Product.id == product_id).with_for_update()
    )
    product = (await session.scalars(product_statement)).one_or_none()

    if product is None:
        return None

    variants_statement = (
        select(ProductVariant)
        .where(ProductVariant.product_id == product.id)
        .with_for_update()
    )
    variants = (await session.scalars(variants_statement)).all()

    product.is_active = False

    for variant in variants:
        variant.is_active = False

    await session.flush()

    return product


@dataclass(frozen=True)
class CreatedProductVariant:
    variant: ProductVariant
    images: tuple[ProductImage, ...]


async def create_product_variant(
    session: AsyncSession,
    product_id: UUID,
    variant_data: NewProductVariant,
    actor_user_id: UUID | None = None,
) -> CreatedProductVariant | None:
    if not variant_data.images:
        raise ValueError("product variant must have at least one image")

    product = await session.get(Product, product_id)

    if product is None:
        return None

    variant = ProductVariant(
        product_id=product.id,
        sku=variant_data.sku,
        title=variant_data.title,
        price_amount=variant_data.price_amount,
        cost_amount=variant_data.cost_amount,
        currency=variant_data.currency,
        stock_quantity=0,
        is_active=variant_data.is_active,
    )
    session.add(variant)
    await session.flush()

    if variant_data.stock_quantity:
        apply_inventory_movement(
            session=session,
            product_variant=variant,
            movement_type=InventoryMovementType.INITIAL_STOCK,
            stock_quantity_delta=variant_data.stock_quantity,
            reserved_quantity_delta=0,
            actor_user_id=actor_user_id,
            reason="Initial stock for new product variant",
        )

    images = tuple(
        ProductImage(
            product_variant_id=variant.id,
            image_url=image_data.image_url,
            sort_order=image_data.sort_order,
        )
        for image_data in variant_data.images
    )
    session.add_all(images)
    await session.flush()

    return CreatedProductVariant(
        variant=variant,
        images=images,
    )


class ProductVariantStockQuantityError(ValueError):
    pass


class ProductVariantImageMinimumCountError(ValueError):
    pass


class ProductImageMinimumCountError(ValueError):
    pass


async def add_product_image(
    session: AsyncSession, product_id: UUID, image_data: NewProductImage
) -> ProductImage | None:
    product = await session.get(Product, product_id)
    if product is None:
        return None
    image = ProductImage(
        product_id=product.id,
        image_url=image_data.image_url,
        sort_order=image_data.sort_order,
    )
    session.add(image)
    await session.flush()
    return image


async def replace_product_image(
    session: AsyncSession, image_id: UUID, image_url: str
) -> ProductImage | None:
    image = (
        await session.scalars(
            select(ProductImage)
            .where(ProductImage.id == image_id, ProductImage.product_id.is_not(None))
            .with_for_update()
        )
    ).one_or_none()
    if image is None:
        return None
    image.image_url = image_url
    await session.flush()
    return image


async def move_product_image(
    session: AsyncSession, image_id: UUID, target_position: int
) -> ProductImage | None:
    image = (
        await session.scalars(
            select(ProductImage)
            .where(ProductImage.id == image_id, ProductImage.product_id.is_not(None))
            .with_for_update()
        )
    ).one_or_none()
    if image is None:
        return None
    images = list(
        (
            await session.scalars(
                select(ProductImage)
                .where(ProductImage.product_id == image.product_id)
                .order_by(
                    ProductImage.sort_order, ProductImage.created_at, ProductImage.id
                )
                .with_for_update()
            )
        ).all()
    )
    images.remove(image)
    images.insert(min(target_position, len(images)), image)
    for position, item in enumerate(images):
        item.sort_order = position
    await session.flush()
    return image


async def delete_product_image(
    session: AsyncSession, image_id: UUID
) -> ProductImage | None:
    image = (
        await session.scalars(
            select(ProductImage)
            .where(ProductImage.id == image_id, ProductImage.product_id.is_not(None))
            .with_for_update()
        )
    ).one_or_none()
    if image is None:
        return None
    images = (
        await session.scalars(
            select(ProductImage)
            .where(ProductImage.product_id == image.product_id)
            .with_for_update()
        )
    ).all()
    if len(images) <= 1:
        raise ProductImageMinimumCountError("a product must retain an image")
    await session.delete(image)
    await session.flush()
    return image


async def add_product_variant_image(
    session: AsyncSession,
    product_variant_id: UUID,
    image_data: NewProductImage,
) -> ProductImage | None:
    variant = await session.get(ProductVariant, product_variant_id)
    if variant is None:
        return None

    image = ProductImage(
        product_variant_id=variant.id,
        image_url=image_data.image_url,
        sort_order=image_data.sort_order,
    )
    session.add(image)
    await session.flush()
    return image


async def replace_product_variant_image(
    session: AsyncSession,
    image_id: UUID,
    image_url: str,
) -> ProductImage | None:
    statement = (
        select(ProductImage)
        .where(
            ProductImage.id == image_id,
            ProductImage.product_variant_id.is_not(None),
        )
        .with_for_update()
    )
    image = (await session.scalars(statement)).one_or_none()
    if image is None:
        return None

    image.image_url = image_url
    await session.flush()
    return image


async def move_product_variant_image(
    session: AsyncSession,
    image_id: UUID,
    target_position: int,
) -> ProductImage | None:
    target_statement = (
        select(ProductImage)
        .where(
            ProductImage.id == image_id,
            ProductImage.product_variant_id.is_not(None),
        )
        .with_for_update()
    )
    target_image = (await session.scalars(target_statement)).one_or_none()
    if target_image is None or target_image.product_variant_id is None:
        return None

    images_statement = (
        select(ProductImage)
        .where(ProductImage.product_variant_id == target_image.product_variant_id)
        .order_by(
            ProductImage.sort_order,
            ProductImage.created_at,
            ProductImage.id,
        )
        .with_for_update()
    )
    images = list((await session.scalars(images_statement)).all())
    images.remove(target_image)
    images.insert(min(target_position, len(images)), target_image)

    for position, image in enumerate(images):
        image.sort_order = position

    await session.flush()
    return target_image


async def delete_product_variant_image(
    session: AsyncSession,
    image_id: UUID,
) -> ProductImage | None:
    target_statement = (
        select(ProductImage)
        .where(
            ProductImage.id == image_id,
            ProductImage.product_variant_id.is_not(None),
        )
        .with_for_update()
    )
    image = (await session.scalars(target_statement)).one_or_none()
    if image is None or image.product_variant_id is None:
        return None

    images_statement = (
        select(ProductImage)
        .where(ProductImage.product_variant_id == image.product_variant_id)
        .with_for_update()
    )
    images = (await session.scalars(images_statement)).all()
    if len(images) <= 1:
        raise ProductVariantImageMinimumCountError(
            "a product variant must have at least one image",
        )

    await session.delete(image)
    await session.flush()
    return image


@dataclass(frozen=True)
class ProductVariantUpdate:
    sku: str | None = None
    title: str | None = None
    price_amount: int | None = None
    cost_amount: int | None = None
    stock_quantity: int | None = None
    currency: str | None = None
    is_active: bool | None = None


async def update_product_variant(
    session: AsyncSession,
    product_variant_id: UUID,
    variant_update: ProductVariantUpdate,
    actor_user_id: UUID | None = None,
    stock_adjustment_reason: str | None = None,
) -> ProductVariant | None:
    statement = (
        select(ProductVariant)
        .where(ProductVariant.id == product_variant_id)
        .with_for_update()
    )
    variant = (await session.scalars(statement)).one_or_none()

    if variant is None:
        return None

    if (
        variant_update.stock_quantity is not None
        and variant_update.stock_quantity < variant.reserved_quantity
    ):
        raise ProductVariantStockQuantityError(
            "stock quantity cannot be below reserved quantity",
        )

    if variant_update.sku is not None:
        variant.sku = variant_update.sku

    if variant_update.title is not None:
        variant.title = variant_update.title

    if variant_update.price_amount is not None:
        variant.price_amount = variant_update.price_amount

    if variant_update.cost_amount is not None:
        variant.cost_amount = variant_update.cost_amount

    if (
        variant_update.stock_quantity is not None
        and variant_update.stock_quantity != variant.stock_quantity
    ):
        apply_inventory_movement(
            session=session,
            product_variant=variant,
            movement_type=InventoryMovementType.ADJUSTMENT,
            stock_quantity_delta=(
                variant_update.stock_quantity - variant.stock_quantity
            ),
            reserved_quantity_delta=0,
            actor_user_id=actor_user_id,
            reason=(stock_adjustment_reason or "Administrative stock adjustment"),
        )

    if variant_update.currency is not None:
        variant.currency = variant_update.currency

    if variant_update.is_active is not None:
        variant.is_active = variant_update.is_active

    await session.flush()

    return variant


async def archive_product_variant(
    session: AsyncSession,
    product_variant_id: UUID,
) -> ProductVariant | None:
    statement = (
        select(ProductVariant)
        .where(ProductVariant.id == product_variant_id)
        .with_for_update()
    )
    variant = (await session.scalars(statement)).one_or_none()

    if variant is None:
        return None

    variant.is_active = False

    await session.flush()

    return variant
