import asyncio
from secrets import token_hex
from unittest.mock import AsyncMock
from uuid import UUID

import pytest

from app.db.models.product import Product, ProductImage, ProductVariant
from app.db.session import async_session_factory, engine
from app.services.products import (
    NewProduct,
    NewProductImage,
    NewProductVariant,
    create_product_with_variant,
)


def test_create_product_with_variant_does_not_commit_transaction() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        product_id: UUID
        variant_id: UUID
        image_ids: tuple[UUID, ...]
        product_image_url = f"https://cdn.example.com/products/{suffix}/main.jpg"
        product_detail_image_url = (
            f"https://cdn.example.com/products/{suffix}/detail.jpg"
        )
        variant_image_url = f"https://cdn.example.com/variants/{suffix}/main.jpg"

        try:
            async with async_session_factory() as session:
                created = await create_product_with_variant(
                    session=session,
                    product_data=NewProduct(
                        slug=f"pod-{suffix}",
                        title="Pod device",
                        description="Test product",
                        images=(
                            NewProductImage(image_url=product_image_url),
                            NewProductImage(
                                image_url=product_detail_image_url,
                                sort_order=1,
                            ),
                        ),
                        sort_order=2,
                    ),
                    variant_data=NewProductVariant(
                        sku=f"POD-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=129900,
                        cost_amount=80000,
                        stock_quantity=10,
                        images=(NewProductImage(image_url=variant_image_url),),
                    ),
                )

                product_id = created.product.id
                variant_id = created.variant.id

                assert created.variant.product_id == product_id
                assert created.product.sort_order == 2
                assert created.variant.currency == "EUR"
                assert created.variant.price_amount == 129900
                assert created.variant.cost_amount == 80000
                assert created.variant.stock_quantity == 10
                assert [image.image_url for image in created.product_images] == [
                    product_image_url,
                    product_detail_image_url,
                ]
                assert [image.image_url for image in created.variant_images] == [
                    variant_image_url,
                ]
                assert all(
                    image.product_id == created.product.id
                    and image.product_variant_id is None
                    for image in created.product_images
                )
                assert all(
                    image.product_id is None
                    and image.product_variant_id == created.variant.id
                    for image in created.variant_images
                )

                image_ids = tuple(
                    image.id
                    for image in (*created.product_images, *created.variant_images)
                )

                await session.rollback()

            async with async_session_factory() as verification_session:
                assert await verification_session.get(Product, product_id) is None
                assert (
                    await verification_session.get(ProductVariant, variant_id) is None
                )
                for image_id in image_ids:
                    assert (
                        await verification_session.get(ProductImage, image_id) is None
                    )
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_create_product_with_variant_requires_images() -> None:
    async def scenario() -> None:
        session = AsyncMock()
        valid_image = NewProductImage(
            image_url="https://cdn.example.com/products/main.jpg",
        )

        with pytest.raises(ValueError, match="product must have at least one image"):
            await create_product_with_variant(
                session=session,
                product_data=NewProduct(
                    slug="pod",
                    title="Pod device",
                    description=None,
                    images=(),
                ),
                variant_data=NewProductVariant(
                    sku="POD-001",
                    title="Mango, 20 mg",
                    price_amount=129900,
                    cost_amount=80000,
                    stock_quantity=10,
                    images=(valid_image,),
                ),
            )

        with pytest.raises(
            ValueError,
            match="product variant must have at least one image",
        ):
            await create_product_with_variant(
                session=session,
                product_data=NewProduct(
                    slug="pod",
                    title="Pod device",
                    description=None,
                    images=(valid_image,),
                ),
                variant_data=NewProductVariant(
                    sku="POD-001",
                    title="Mango, 20 mg",
                    price_amount=129900,
                    cost_amount=80000,
                    stock_quantity=10,
                    images=(),
                ),
            )

    asyncio.run(scenario())
