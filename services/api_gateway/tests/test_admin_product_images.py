from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import admin_products as admin_products_api
from app.api import dependencies
from app.db.models.product import ProductImage
from app.db.session import get_db_session
from app.main import app
from app.services.products import (
    ProductImageMinimumCountError,
    ProductVariantImageMinimumCountError,
)

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"
VARIANT_ID = UUID("00000000-0000-0000-0000-000000000102")
PRODUCT_ID = UUID("00000000-0000-0000-0000-000000000101")
IMAGE_ID = UUID("00000000-0000-0000-0000-000000000104")

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_image() -> ProductImage:
    image = ProductImage(
        product_variant_id=VARIANT_ID,
        image_url="https://cdn.example.com/variants/new.webp",
        sort_order=1,
    )
    image.id = IMAGE_ID
    return image


@pytest.fixture
def fake_image_mutations(monkeypatch: pytest.MonkeyPatch) -> FakeDbSession:
    db_session = FakeDbSession()

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_add_variant_image_is_internal_and_commits(
    fake_image_mutations: FakeDbSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    add_image = AsyncMock(return_value=build_image())
    monkeypatch.setattr(admin_products_api, "add_product_variant_image", add_image)

    response = client.post(
        f"/internal/admin/products/variants/{VARIANT_ID}/images",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={
            "image_url": "https://cdn.example.com/variants/new.webp",
            "sort_order": 1,
        },
    )

    assert response.status_code == 201
    assert response.json()["id"] == str(IMAGE_ID)
    add_image.assert_awaited_once()
    fake_image_mutations.commit.assert_awaited_once_with()


def test_move_variant_image_is_internal_and_commits(
    fake_image_mutations: FakeDbSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    move_image = AsyncMock(return_value=build_image())
    monkeypatch.setattr(admin_products_api, "move_product_variant_image", move_image)

    response = client.post(
        f"/internal/admin/products/variant-images/{IMAGE_ID}/move",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={"position": 0},
    )

    assert response.status_code == 200
    assert response.json()["sort_order"] == 1
    move_image.assert_awaited_once()
    fake_image_mutations.commit.assert_awaited_once_with()


def test_delete_last_variant_image_is_rejected(
    fake_image_mutations: FakeDbSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delete_image = AsyncMock(
        side_effect=ProductVariantImageMinimumCountError("last image"),
    )
    monkeypatch.setattr(
        admin_products_api,
        "delete_product_variant_image",
        delete_image,
    )

    response = client.delete(
        f"/internal/admin/products/variant-images/{IMAGE_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "A product variant must retain at least one image",
    }
    fake_image_mutations.rollback.assert_awaited_once_with()


def test_add_product_image_requires_internal_secret(
    fake_image_mutations: FakeDbSession,
) -> None:
    response = client.post(
        f"/internal/admin/products/{PRODUCT_ID}/images",
        json={
            "image_url": "https://cdn.example.com/products/new.webp",
            "sort_order": 0,
        },
    )

    assert response.status_code == 401
    fake_image_mutations.commit.assert_not_awaited()


def test_add_product_image_commits(
    fake_image_mutations: FakeDbSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    image = ProductImage(
        product_id=PRODUCT_ID,
        image_url="https://cdn.example.com/products/new.webp",
        sort_order=0,
    )
    image.id = IMAGE_ID
    add_image = AsyncMock(return_value=image)
    monkeypatch.setattr(admin_products_api, "add_product_image", add_image)

    response = client.post(
        f"/internal/admin/products/{PRODUCT_ID}/images",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={"image_url": image.image_url, "sort_order": 0},
    )

    assert response.status_code == 201
    assert response.json()["id"] == str(IMAGE_ID)
    add_image.assert_awaited_once()
    fake_image_mutations.commit.assert_awaited_once_with()


def test_delete_last_product_image_is_rejected(
    fake_image_mutations: FakeDbSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        admin_products_api,
        "delete_product_image",
        AsyncMock(side_effect=ProductImageMinimumCountError("last image")),
    )

    response = client.delete(
        f"/internal/admin/products/product-images/{IMAGE_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 409
    fake_image_mutations.rollback.assert_awaited_once_with()
