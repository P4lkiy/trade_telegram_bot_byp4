import asyncio
from secrets import token_hex
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy import select

from app.db.models.inventory import InventoryMovement, InventoryMovementType
from app.db.models.product import Product, ProductImage, ProductVariant
from app.db.session import async_session_factory, engine
from app.services.products import (
    NewProduct,
    NewProductImage,
    NewProductVariant,
    create_product_with_variant,
    get_admin_product_by_id,
    list_admin_products,
    ProductUpdate,
    update_product,
    archive_product,
    create_product_variant,
    ProductVariantStockQuantityError,
    ProductVariantUpdate,
    update_product_variant,
    archive_product_variant,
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
                movements = tuple(
                    (
                        await session.scalars(
                            select(InventoryMovement).where(
                                InventoryMovement.product_variant_id
                                == created.variant.id,
                            ),
                        )
                    ).all(),
                )
                assert len(movements) == 1
                assert movements[0].movement_type is InventoryMovementType.INITIAL_STOCK
                assert movements[0].stock_quantity_delta == 10
                assert movements[0].reserved_quantity_delta == 0
                assert movements[0].stock_quantity_after == 10
                assert movements[0].reserved_quantity_after == 0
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


def test_admin_product_queries_include_internal_details() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        try:
            async with async_session_factory() as session:
                try:
                    product = Product(
                        slug=f"admin-pod-{suffix}",
                        title="Archived pod device",
                        description="Internal product details",
                        is_active=False,
                        sort_order=4,
                    )
                    session.add(product)
                    await session.flush()

                    active_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"ADMIN-ACTIVE-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=129900,
                        cost_amount=80000,
                        stock_quantity=5,
                        reserved_quantity=2,
                        is_active=True,
                    )
                    disabled_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"ADMIN-DISABLED-{suffix}",
                        title="Berry, 20 mg",
                        price_amount=119900,
                        cost_amount=75000,
                        stock_quantity=0,
                        reserved_quantity=0,
                        is_active=False,
                    )
                    session.add_all(
                        [
                            active_variant,
                            disabled_variant,
                        ],
                    )
                    await session.flush()

                    session.add_all(
                        [
                            ProductImage(
                                product_id=product.id,
                                image_url=(
                                    f"https://cdn.example.com/{suffix}/product-detail.jpg"
                                ),
                                sort_order=1,
                            ),
                            ProductImage(
                                product_id=product.id,
                                image_url=(
                                    f"https://cdn.example.com/{suffix}/product-main.jpg"
                                ),
                                sort_order=0,
                            ),
                            ProductImage(
                                product_variant_id=active_variant.id,
                                image_url=(
                                    f"https://cdn.example.com/{suffix}/mango.jpg"
                                ),
                                sort_order=0,
                            ),
                        ],
                    )
                    await session.flush()

                    products = await list_admin_products(
                        session=session,
                        limit=100,
                        offset=0,
                    )
                    admin_product = next(
                        item for item in products if item.id == product.id
                    )

                    assert admin_product.slug == product.slug
                    assert admin_product.is_active is False
                    assert [image.image_url for image in admin_product.images] == [
                        f"https://cdn.example.com/{suffix}/product-main.jpg",
                        f"https://cdn.example.com/{suffix}/product-detail.jpg",
                    ]

                    mango_variant = next(
                        variant
                        for variant in admin_product.variants
                        if variant.id == active_variant.id
                    )
                    assert mango_variant.sku == active_variant.sku
                    assert mango_variant.cost_amount == 80000
                    assert mango_variant.stock_quantity == 5
                    assert mango_variant.reserved_quantity == 2
                    assert mango_variant.available_quantity == 3
                    assert mango_variant.is_active is True
                    assert [image.image_url for image in mango_variant.images] == [
                        f"https://cdn.example.com/{suffix}/mango.jpg",
                    ]

                    found_product = await get_admin_product_by_id(
                        session=session,
                        product_id=product.id,
                    )
                    assert found_product == admin_product

                    missing_product = await get_admin_product_by_id(
                        session=session,
                        product_id=UUID("00000000-0000-0000-0000-000000000999"),
                    )
                    assert missing_product is None
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_update_product_changes_only_requested_fields() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        try:
            async with async_session_factory() as session:
                try:
                    product = Product(
                        slug=f"update-pod-{suffix}",
                        title="Original title",
                        description="Original description",
                        sort_order=3,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    updated_product = await update_product(
                        session=session,
                        product_id=product.id,
                        product_update=ProductUpdate(
                            title="Updated title",
                            sort_order=7,
                        ),
                    )

                    assert updated_product is not None
                    assert updated_product.title == "Updated title"
                    assert updated_product.sort_order == 7
                    assert updated_product.slug == f"update-pod-{suffix}"
                    assert updated_product.description == "Original description"
                    assert updated_product.is_active is True

                    cleared_description_product = await update_product(
                        session=session,
                        product_id=product.id,
                        product_update=ProductUpdate(
                            description=None,
                            description_is_set=True,
                        ),
                    )

                    assert cleared_description_product is not None
                    assert cleared_description_product.description is None

                    missing_product = await update_product(
                        session=session,
                        product_id=UUID(
                            "00000000-0000-0000-0000-000000000998",
                        ),
                        product_update=ProductUpdate(
                            title="Missing product",
                        ),
                    )

                    assert missing_product is None
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_archive_product_deactivates_product_and_variants() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        try:
            async with async_session_factory() as session:
                try:
                    product = Product(
                        slug=f"archive-pod-{suffix}",
                        title="Product to archive",
                        description=None,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    active_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"ARCHIVE-ACTIVE-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=129900,
                        cost_amount=80000,
                        stock_quantity=5,
                        is_active=True,
                    )
                    already_disabled_variant = ProductVariant(
                        product_id=product.id,
                        sku=f"ARCHIVE-DISABLED-{suffix}",
                        title="Berry, 20 mg",
                        price_amount=119900,
                        cost_amount=75000,
                        stock_quantity=3,
                        is_active=False,
                    )
                    session.add_all(
                        [
                            active_variant,
                            already_disabled_variant,
                        ],
                    )
                    await session.flush()

                    archived_product = await archive_product(
                        session=session,
                        product_id=product.id,
                    )

                    assert archived_product is not None
                    assert archived_product.id == product.id
                    assert archived_product.is_active is False
                    assert active_variant.is_active is False
                    assert already_disabled_variant.is_active is False

                    missing_product = await archive_product(
                        session=session,
                        product_id=UUID(
                            "00000000-0000-0000-0000-000000000997",
                        ),
                    )

                    assert missing_product is None
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_create_product_variant_for_existing_product() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        try:
            async with async_session_factory() as session:
                try:
                    product = Product(
                        slug=f"variant-parent-{suffix}",
                        title="Product with variants",
                        description=None,
                    )
                    session.add(product)
                    await session.flush()

                    created_variant = await create_product_variant(
                        session=session,
                        product_id=product.id,
                        variant_data=NewProductVariant(
                            sku=f"VARIANT-{suffix}",
                            title="Berry, 20 mg",
                            price_amount=119900,
                            cost_amount=75000,
                            stock_quantity=8,
                            images=(
                                NewProductImage(
                                    image_url=(
                                        f"https://cdn.example.com/{suffix}/berry.jpg"
                                    ),
                                ),
                            ),
                        ),
                    )

                    assert created_variant is not None
                    assert created_variant.variant.product_id == product.id
                    assert created_variant.variant.sku == f"VARIANT-{suffix}"
                    assert created_variant.variant.price_amount == 119900
                    assert created_variant.variant.cost_amount == 75000
                    assert created_variant.variant.stock_quantity == 8
                    assert created_variant.variant.reserved_quantity == 0
                    assert created_variant.variant.currency == "EUR"
                    assert [image.image_url for image in created_variant.images] == [
                        f"https://cdn.example.com/{suffix}/berry.jpg",
                    ]
                    assert all(
                        image.product_id is None
                        and image.product_variant_id == created_variant.variant.id
                        for image in created_variant.images
                    )

                    missing_product_variant = await create_product_variant(
                        session=session,
                        product_id=UUID(
                            "00000000-0000-0000-0000-000000000996",
                        ),
                        variant_data=NewProductVariant(
                            sku=f"MISSING-{suffix}",
                            title="Missing product variant",
                            price_amount=119900,
                            cost_amount=75000,
                            stock_quantity=1,
                            images=(
                                NewProductImage(
                                    image_url=(
                                        f"https://cdn.example.com/{suffix}/missing.jpg"
                                    ),
                                ),
                            ),
                        ),
                    )

                    assert missing_product_variant is None

                    with pytest.raises(
                        ValueError,
                        match="product variant must have at least one image",
                    ):
                        await create_product_variant(
                            session=session,
                            product_id=product.id,
                            variant_data=NewProductVariant(
                                sku=f"EMPTY-{suffix}",
                                title="Variant without image",
                                price_amount=119900,
                                cost_amount=75000,
                                stock_quantity=1,
                                images=(),
                            ),
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_update_product_variant_respects_reserved_quantity() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        try:
            async with async_session_factory() as session:
                try:
                    product = Product(
                        slug=f"variant-update-parent-{suffix}",
                        title="Product with editable variant",
                        description=None,
                    )
                    session.add(product)
                    await session.flush()

                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"UPDATE-VARIANT-{suffix}",
                        title="Original variant",
                        price_amount=119900,
                        cost_amount=75000,
                        stock_quantity=5,
                        reserved_quantity=2,
                        is_active=True,
                    )
                    session.add(variant)
                    await session.flush()

                    updated_variant = await update_product_variant(
                        session=session,
                        product_variant_id=variant.id,
                        variant_update=ProductVariantUpdate(
                            title="Updated variant",
                            price_amount=129900,
                            cost_amount=80000,
                            stock_quantity=3,
                            is_active=False,
                        ),
                    )

                    assert updated_variant is not None
                    assert updated_variant.title == "Updated variant"
                    assert updated_variant.price_amount == 129900
                    assert updated_variant.cost_amount == 80000
                    assert updated_variant.stock_quantity == 3
                    assert updated_variant.reserved_quantity == 2
                    assert updated_variant.is_active is False
                    assert updated_variant.sku == f"UPDATE-VARIANT-{suffix}"

                    with pytest.raises(
                        ProductVariantStockQuantityError,
                        match="stock quantity cannot be below reserved quantity",
                    ):
                        await update_product_variant(
                            session=session,
                            product_variant_id=variant.id,
                            variant_update=ProductVariantUpdate(
                                stock_quantity=1,
                            ),
                        )

                    assert variant.stock_quantity == 3

                    missing_variant = await update_product_variant(
                        session=session,
                        product_variant_id=UUID(
                            "00000000-0000-0000-0000-000000000995",
                        ),
                        variant_update=ProductVariantUpdate(
                            title="Missing variant",
                        ),
                    )

                    assert missing_variant is None
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_archive_product_variant_deactivates_only_variant() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        try:
            async with async_session_factory() as session:
                try:
                    product = Product(
                        slug=f"variant-archive-parent-{suffix}",
                        title="Product with archivable variant",
                        description=None,
                        is_active=True,
                    )
                    session.add(product)
                    await session.flush()

                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"ARCHIVE-VARIANT-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=129900,
                        cost_amount=80000,
                        stock_quantity=5,
                        reserved_quantity=2,
                        is_active=True,
                    )
                    session.add(variant)
                    await session.flush()

                    archived_variant = await archive_product_variant(
                        session=session,
                        product_variant_id=variant.id,
                    )

                    assert archived_variant is not None
                    assert archived_variant.id == variant.id
                    assert archived_variant.is_active is False
                    assert archived_variant.stock_quantity == 5
                    assert archived_variant.reserved_quantity == 2
                    assert product.is_active is True

                    missing_variant = await archive_product_variant(
                        session=session,
                        product_variant_id=UUID(
                            "00000000-0000-0000-0000-000000000994",
                        ),
                    )

                    assert missing_variant is None
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
