from dataclasses import replace
from uuid import UUID, uuid4

from app.clients.api_gateway import (
    AdminProductDetails,
    AdminProductImage,
    AdminProductSummary,
    AdminProductVariantSummary,
)
from app.routers.product_browser import (
    build_edit_cancel_keyboard,
    build_product_details_keyboard,
    build_products_keyboard,
    format_product_details,
)
from app.routers.product_image_management import manager_keyboard
from app.routers.product_variant_management import (
    build_photo_manager_keyboard,
    build_variant_cancel_keyboard,
    build_variant_keyboard,
    format_variant_details,
)


def build_product() -> AdminProductDetails:
    product_id = UUID("00000000-0000-0000-0000-000000000010")
    return AdminProductDetails(
        id=product_id,
        slug="the-great-gatsby",
        title="The Great Gatsby",
        description="A novel",
        sort_order=0,
        is_active=True,
        images=(
            AdminProductImage(
                id=UUID("00000000-0000-0000-0000-000000000011"),
                image_url="https://images.example/gatsby.webp",
                sort_order=0,
            ),
        ),
        variants=(
            AdminProductVariantSummary(
                id=UUID("00000000-0000-0000-0000-000000000012"),
                product_id=product_id,
                title="Hardcover",
                sku="GATSBY-HC",
                price_amount=1999,
                cost_amount=900,
                currency="EUR",
                stock_quantity=8,
                reserved_quantity=1,
                available_quantity=7,
                is_active=True,
                images=(
                    AdminProductImage(
                        id=UUID("00000000-0000-0000-0000-000000000013"),
                        image_url="https://images.example/gatsby-hardcover.webp",
                        sort_order=0,
                    ),
                ),
            ),
        ),
    )


def test_product_list_buttons_open_the_selected_product() -> None:
    product = build_product()
    keyboard = build_products_keyboard(
        (
            AdminProductSummary(
                id=product.id,
                title=product.title,
                is_active=True,
            ),
        )
    )

    assert keyboard.inline_keyboard[0][0].callback_data == (f"admin:p:o:{product.id}")


def test_product_card_shows_management_actions() -> None:
    product = build_product()
    callbacks = [
        button.callback_data
        for row in build_product_details_keyboard(product).inline_keyboard
        for button in row
    ]
    text = format_product_details(product)

    assert "доступно: 7" in text
    assert f"admin:p:t:{product.id}" in callbacks
    assert f"admin:p:x:{product.id}" in callbacks
    assert f"admin:p:r:{product.id}" in callbacks
    assert f"admin:v:o:{product.variants[0].id}" in callbacks
    assert all(len(callback.encode("utf-8")) <= 64 for callback in callbacks)


def test_edit_cancel_button_returns_to_the_same_product() -> None:
    product = build_product()
    callback_data = (
        build_edit_cancel_keyboard(product.id).inline_keyboard[0][0].callback_data
    )

    assert callback_data == f"admin:p:c:{product.id}"
    assert len(callback_data.encode("utf-8")) <= 64


def test_variant_card_keeps_sensitive_stock_actions_auditable() -> None:
    variant = build_product().variants[0]
    callbacks = [
        button.callback_data
        for row in build_variant_keyboard(variant).inline_keyboard
        for button in row
    ]
    cancel_callback = (
        build_variant_cancel_keyboard(variant.id).inline_keyboard[0][0].callback_data
    )
    text = format_variant_details(variant)

    assert "Себестоимость: 9.00 EUR" in text
    assert "В резерве: 1" in text
    assert f"admin:v:q:{variant.id}" in callbacks
    assert f"admin:v:x:{variant.id}" in callbacks
    assert f"admin:v:r:{variant.id}" in callbacks
    assert cancel_callback == f"admin:v:z:{variant.id}"
    assert all(len(callback.encode("utf-8")) <= 64 for callback in callbacks)


def test_photo_manager_uses_short_callbacks() -> None:
    variant = build_product().variants[0]
    callbacks = [
        button.callback_data
        for row in build_photo_manager_keyboard(variant).inline_keyboard
        for button in row
    ]

    assert f"admin:v:g:{variant.id}" in callbacks
    assert f"admin:i:r:{variant.images[0].id}" in callbacks
    assert f"admin:i:m:{variant.images[0].id}" in callbacks
    assert all(len(callback.encode("utf-8")) <= 64 for callback in callbacks)


def test_product_card_paginates_variants_and_limits_description() -> None:
    product = build_product()
    variants = tuple(replace(product.variants[0], id=uuid4()) for _ in range(25))
    product = replace(product, description="a" * 5_000, variants=variants)

    first = build_product_details_keyboard(product)
    second = build_product_details_keyboard(product, variant_offset=10)
    callbacks = [
        button.callback_data for row in first.inline_keyboard for button in row
    ]

    assert f"admin:p:v:10:{product.id}" in callbacks
    assert sum(value.startswith("admin:v:o:") for value in callbacks) == 10
    assert (
        sum(
            button.callback_data.startswith("admin:v:o:")
            for row in second.inline_keyboard
            for button in row
        )
        == 10
    )
    assert len(format_product_details(product)) < 4_096


def test_product_image_manager_has_add_and_replace_actions() -> None:
    product = build_product()
    callbacks = [
        button.callback_data
        for row in manager_keyboard(product, max_images=10).inline_keyboard
        for button in row
    ]

    assert f"ad:p:add:{product.id}" in callbacks
    assert f"ad:p:rep:{product.images[0].id}" in callbacks
    assert f"ad:p:del:{product.images[0].id}" not in callbacks
    assert all(len(callback.encode("utf-8")) <= 64 for callback in callbacks)
