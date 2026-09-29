import asyncio
from secrets import token_hex

from app.db.models.product import Product, ProductImage, ProductVariant
from app.db.session import async_session_factory, engine
from app.services.catalog import (
    get_catalog_product_by_slug,
    list_catalog_products,
)


def test_catalog_returns_visible_products_with_availability() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        visible_available = Product(
            slug=f"available-{suffix}",
            title="Available product",
            description="In stock",
            sort_order=1,
            is_active=True,
        )
        visible_sold_out = Product(
            slug=f"sold-out-{suffix}",
            title="Sold out product",
            description="Out of stock",
            sort_order=2,
            is_active=True,
        )
        visible_without_variants = Product(
            slug=f"no-variants-{suffix}",
            title="No variants product",
            description=None,
            sort_order=3,
            is_active=True,
        )
        hidden_product = Product(
            slug=f"hidden-{suffix}",
            title="Hidden product",
            description=None,
            sort_order=0,
            is_active=False,
        )

        try:
            async with async_session_factory() as session:
                try:
                    session.add_all(
                        [
                            visible_available,
                            visible_sold_out,
                            visible_without_variants,
                            hidden_product,
                        ],
                    )
                    await session.flush()

                    available_variant = ProductVariant(
                        product_id=visible_available.id,
                        sku=f"AVAILABLE-{suffix}",
                        title="Available",
                        price_amount=129900,
                        cost_amount=80000,
                        stock_quantity=5,
                        is_active=True,
                    )
                    disabled_variant = ProductVariant(
                        product_id=visible_available.id,
                        sku=f"DISABLED-{suffix}",
                        title="Disabled",
                        price_amount=139900,
                        cost_amount=85000,
                        stock_quantity=4,
                        is_active=False,
                    )
                    fully_reserved_variant = ProductVariant(
                        product_id=visible_available.id,
                        sku=f"RESERVED-{suffix}",
                        title="Fully reserved",
                        price_amount=149900,
                        cost_amount=90000,
                        stock_quantity=5,
                        reserved_quantity=5,
                        is_active=True,
                    )
                    sold_out_variant = ProductVariant(
                        product_id=visible_sold_out.id,
                        sku=f"SOLDOUT-{suffix}",
                        title="Sold out",
                        price_amount=99900,
                        cost_amount=60000,
                        stock_quantity=0,
                        is_active=True,
                    )
                    session.add_all(
                        [
                            available_variant,
                            disabled_variant,
                            fully_reserved_variant,
                            sold_out_variant,
                        ],
                    )
                    await session.flush()

                    session.add_all(
                        [
                            ProductImage(
                                product_id=visible_available.id,
                                image_url=(
                                    f"https://cdn.example.com/{suffix}/second.jpg"
                                ),
                                sort_order=1,
                            ),
                            ProductImage(
                                product_id=visible_available.id,
                                image_url=(
                                    f"https://cdn.example.com/{suffix}/first.jpg"
                                ),
                                sort_order=0,
                            ),
                            ProductImage(
                                product_variant_id=available_variant.id,
                                image_url=(
                                    f"https://cdn.example.com/{suffix}/variant.jpg"
                                ),
                                sort_order=0,
                            ),
                        ],
                    )
                    await session.flush()

                    catalog = await list_catalog_products(
                        session=session,
                        limit=100,
                        offset=0,
                    )

                    assert [
                        product.slug for product in catalog if suffix in product.slug
                    ] == [
                        visible_available.slug,
                        visible_sold_out.slug,
                        visible_without_variants.slug,
                    ]

                    products_by_slug = {product.slug: product for product in catalog}
                    available_product = products_by_slug[visible_available.slug]
                    sold_out_product = products_by_slug[visible_sold_out.slug]
                    no_variants_product = products_by_slug[
                        visible_without_variants.slug
                    ]

                    assert available_product.is_available is True
                    assert [image.image_url for image in available_product.images] == [
                        f"https://cdn.example.com/{suffix}/first.jpg",
                        f"https://cdn.example.com/{suffix}/second.jpg",
                    ]

                    variants_by_title = {
                        variant.title: variant for variant in available_product.variants
                    }
                    assert variants_by_title["Available"].is_available is True
                    assert variants_by_title["Disabled"].is_available is False
                    assert variants_by_title["Disabled"].is_active is False
                    assert variants_by_title["Available"].available_quantity == 5
                    assert variants_by_title["Fully reserved"].available_quantity == 0
                    assert variants_by_title["Fully reserved"].is_active is True
                    assert variants_by_title["Fully reserved"].is_available is False
                    assert [
                        image.image_url
                        for image in variants_by_title["Available"].images
                    ] == [
                        f"https://cdn.example.com/{suffix}/variant.jpg",
                    ]
                    assert not hasattr(
                        variants_by_title["Available"],
                        "cost_amount",
                    )
                    assert not hasattr(
                        variants_by_title["Available"],
                        "sku",
                    )
                    assert not hasattr(
                        variants_by_title["Available"],
                        "stock_quantity",
                    )

                    assert sold_out_product.is_available is False
                    assert sold_out_product.variants[0].is_available is False
                    assert sold_out_product.variants[0].available_quantity == 0

                    assert no_variants_product.is_available is False
                    assert no_variants_product.variants == ()

                    detailed_product = await get_catalog_product_by_slug(
                        session=session,
                        slug=visible_available.slug,
                    )
                    assert detailed_product == available_product

                    hidden_product_result = await get_catalog_product_by_slug(
                        session=session,
                        slug=hidden_product.slug,
                    )
                    assert hidden_product_result is None
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
