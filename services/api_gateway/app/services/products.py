from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.product import Product, ProductImage, ProductVariant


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


async def create_product_with_variant(
    session: AsyncSession,
    product_data: NewProduct,
    variant_data: NewProductVariant,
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
        stock_quantity=variant_data.stock_quantity,
        is_active=variant_data.is_active,
    )
    session.add(variant)
    await session.flush()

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
