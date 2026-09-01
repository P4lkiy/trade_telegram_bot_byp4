from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.product import Product, ProductImage, ProductVariant


@dataclass(frozen=True)
class CatalogImage:
    image_url: str
    sort_order: int


@dataclass(frozen=True)
class CatalogVariant:
    id: UUID
    title: str
    price_amount: int
    currency: str
    available_quantity: int
    is_active: bool
    is_available: bool
    images: tuple[CatalogImage, ...]


@dataclass(frozen=True)
class CatalogProduct:
    id: UUID
    slug: str
    title: str
    description: str | None
    is_available: bool
    images: tuple[CatalogImage, ...]
    variants: tuple[CatalogVariant, ...]


async def list_catalog_products(
    session: AsyncSession,
    limit: int,
    offset: int,
) -> tuple[CatalogProduct, ...]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")

    if offset < 0:
        raise ValueError("offset must not be negative")

    product_statement = (
        select(Product)
        .where(Product.is_active.is_(True))
        .order_by(
            Product.sort_order,
            Product.title,
            Product.id,
        )
        .limit(limit)
        .offset(offset)
    )
    products = (await session.scalars(product_statement)).all()

    return await build_catalog_products(
        session=session,
        products=products,
    )


async def get_catalog_product_by_slug(
    session: AsyncSession,
    slug: str,
) -> CatalogProduct | None:
    product_statement = select(Product).where(
        Product.slug == slug,
        Product.is_active.is_(True),
    )
    product = (await session.scalars(product_statement)).one_or_none()

    if product is None:
        return None

    catalog_products = await build_catalog_products(
        session=session,
        products=(product,),
    )

    return catalog_products[0] if catalog_products else None


async def build_catalog_products(
    session: AsyncSession,
    products: Sequence[Product],
) -> tuple[CatalogProduct, ...]:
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

    product_images_by_product: dict[UUID, list[CatalogImage]] = defaultdict(list)
    for image in product_images:
        if image.product_id is not None:
            product_images_by_product[image.product_id].append(
                CatalogImage(
                    image_url=image.image_url,
                    sort_order=image.sort_order,
                ),
            )

    variant_images_by_variant: dict[UUID, list[CatalogImage]] = defaultdict(list)
    for image in variant_images:
        if image.product_variant_id is not None:
            variant_images_by_variant[image.product_variant_id].append(
                CatalogImage(
                    image_url=image.image_url,
                    sort_order=image.sort_order,
                ),
            )

    variants_by_product: dict[UUID, list[CatalogVariant]] = defaultdict(list)
    for variant in variants:
        available_quantity = variant.stock_quantity - variant.reserved_quantity
        variants_by_product[variant.product_id].append(
            CatalogVariant(
                id=variant.id,
                title=variant.title,
                price_amount=variant.price_amount,
                currency=variant.currency,
                available_quantity=available_quantity,
                is_active=variant.is_active,
                is_available=(variant.is_active and available_quantity > 0),
                images=tuple(variant_images_by_variant[variant.id]),
            ),
        )

    return tuple(
        CatalogProduct(
            id=product.id,
            slug=product.slug,
            title=product.title,
            description=product.description,
            is_available=any(
                variant.is_available for variant in variants_by_product[product.id]
            ),
            images=tuple(product_images_by_product[product.id]),
            variants=tuple(variants_by_product[product.id]),
        )
        for product in products
    )
