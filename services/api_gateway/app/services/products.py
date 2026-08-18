from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.product import Product, ProductVariant


@dataclass(frozen=True)
class NewProduct:
    slug: str
    title: str
    description: str | None
    sort_order: int = 0
    is_active: bool = True


@dataclass(frozen=True)
class NewProductVariant:
    sku: str
    title: str
    price_amount: int
    cost_amount: int
    stock_quantity: int
    currency: str = "EUR"
    is_active: bool = True


@dataclass(frozen=True)
class CreatedProduct:
    product: Product
    variant: ProductVariant


async def create_product_with_variant(
    session: AsyncSession,
    product_data: NewProduct,
    variant_data: NewProductVariant,
) -> CreatedProduct:
    product = Product(
        slug=product_data.slug,
        title=product_data.title,
        description=product_data.description,
        sort_order=product_data.sort_order,
        is_active=product_data.is_active,
    )
    session.add(product)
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

    return CreatedProduct(
        product=product,
        variant=variant,
    )
