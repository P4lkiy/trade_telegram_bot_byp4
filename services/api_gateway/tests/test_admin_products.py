from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import IntegrityError

from app.api import admin_products as admin_products_api
from app.api import dependencies
from app.db.session import get_db_session
from app.main import app
from app.services.products import NewProduct, NewProductImage, NewProductVariant

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"
ADMIN_ID = UUID("00000000-0000-0000-0000-000000000010")

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_admin_payload() -> dict[str, object]:
    return {
        "telegram_user_id": 1_000_000_001,
        "telegram_username": "mark_admin",
        "first_name": "Mark",
        "last_name": None,
        "language_code": "en",
    }


def build_create_product_payload() -> dict[str, object]:
    return {
        "admin": build_admin_payload(),
        "slug": "pod-device",
        "title": "Pod device",
        "description": "Test product",
        "sort_order": 2,
        "images": [
            {
                "image_url": "https://cdn.example.com/products/pod-device/main.jpg",
            },
            {
                "image_url": "https://cdn.example.com/products/pod-device/detail.jpg",
                "sort_order": 1,
            },
        ],
        "variant": {
            "sku": "POD-001",
            "title": "Mango, 20 mg",
            "price_amount": 129900,
            "cost_amount": 80000,
            "stock_quantity": 10,
            "images": [
                {
                    "image_url": "https://cdn.example.com/variants/pod-001/main.jpg",
                },
            ],
        },
    }


@pytest.fixture
def fake_product_creation(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    product_id = UUID("00000000-0000-0000-0000-000000000001")
    variant_id = UUID("00000000-0000-0000-0000-000000000002")
    product_image_id = UUID("00000000-0000-0000-0000-000000000003")
    product_detail_image_id = UUID("00000000-0000-0000-0000-000000000004")
    variant_image_id = UUID("00000000-0000-0000-0000-000000000005")
    db_session = FakeDbSession()
    create = AsyncMock(
        return_value=SimpleNamespace(
            product=SimpleNamespace(
                id=product_id,
                slug="pod-device",
                title="Pod device",
                description="Test product",
                sort_order=2,
                is_active=True,
            ),
            variant=SimpleNamespace(
                id=variant_id,
                product_id=product_id,
                sku="POD-001",
                title="Mango, 20 mg",
                price_amount=129900,
                cost_amount=80000,
                currency="EUR",
                stock_quantity=10,
                is_active=True,
            ),
            product_images=(
                SimpleNamespace(
                    id=product_image_id,
                    image_url="https://cdn.example.com/products/pod-device/main.jpg",
                    sort_order=0,
                ),
                SimpleNamespace(
                    id=product_detail_image_id,
                    image_url="https://cdn.example.com/products/pod-device/detail.jpg",
                    sort_order=1,
                ),
            ),
            variant_images=(
                SimpleNamespace(
                    id=variant_image_id,
                    image_url="https://cdn.example.com/variants/pod-001/main.jpg",
                    sort_order=0,
                ),
            ),
        ),
    )

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )
    monkeypatch.setattr(
        admin_products_api,
        "create_product_with_variant",
        create,
    )
    monkeypatch.setattr(
        admin_products_api,
        "upsert_admin_user",
        AsyncMock(return_value=SimpleNamespace(id=ADMIN_ID)),
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, create
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_create_product_requires_internal_admin_secret() -> None:
    response = client.post(
        "/internal/admin/products",
        json=build_create_product_payload(),
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_create_product_commits_and_returns_images(
    fake_product_creation: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, create = fake_product_creation

    response = client.post(
        "/internal/admin/products",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_create_product_payload(),
    )

    assert response.status_code == 201
    assert response.json() == {
        "product": {
            "id": "00000000-0000-0000-0000-000000000001",
            "slug": "pod-device",
            "title": "Pod device",
            "description": "Test product",
            "sort_order": 2,
            "is_active": True,
        },
        "variant": {
            "id": "00000000-0000-0000-0000-000000000002",
            "product_id": "00000000-0000-0000-0000-000000000001",
            "sku": "POD-001",
            "title": "Mango, 20 mg",
            "price_amount": 129900,
            "cost_amount": 80000,
            "currency": "EUR",
            "stock_quantity": 10,
            "is_active": True,
        },
        "product_images": [
            {
                "id": "00000000-0000-0000-0000-000000000003",
                "image_url": "https://cdn.example.com/products/pod-device/main.jpg",
                "sort_order": 0,
            },
            {
                "id": "00000000-0000-0000-0000-000000000004",
                "image_url": "https://cdn.example.com/products/pod-device/detail.jpg",
                "sort_order": 1,
            },
        ],
        "variant_images": [
            {
                "id": "00000000-0000-0000-0000-000000000005",
                "image_url": "https://cdn.example.com/variants/pod-001/main.jpg",
                "sort_order": 0,
            },
        ],
    }
    create.assert_awaited_once_with(
        session=db_session,
        product_data=NewProduct(
            slug="pod-device",
            title="Pod device",
            description="Test product",
            images=(
                NewProductImage(
                    image_url="https://cdn.example.com/products/pod-device/main.jpg",
                ),
                NewProductImage(
                    image_url="https://cdn.example.com/products/pod-device/detail.jpg",
                    sort_order=1,
                ),
            ),
            sort_order=2,
        ),
        variant_data=NewProductVariant(
            sku="POD-001",
            title="Mango, 20 mg",
            price_amount=129900,
            cost_amount=80000,
            stock_quantity=10,
            images=(
                NewProductImage(
                    image_url="https://cdn.example.com/variants/pod-001/main.jpg",
                ),
            ),
        ),
        actor_user_id=ADMIN_ID,
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_create_product_rejects_empty_product_images(
    fake_product_creation: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, create = fake_product_creation
    payload = build_create_product_payload()
    payload["images"] = []

    response = client.post(
        "/internal/admin/products",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=payload,
    )

    assert response.status_code == 422
    create.assert_not_awaited()


def test_create_product_without_initial_variant(
    fake_product_creation: tuple[FakeDbSession, AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_session, _ = fake_product_creation
    product_id = UUID("00000000-0000-0000-0000-000000000006")
    image_id = UUID("00000000-0000-0000-0000-000000000007")
    create_standalone_product = AsyncMock(
        return_value=SimpleNamespace(
            product=SimpleNamespace(
                id=product_id,
                slug="pod-device",
                title="Pod device",
                description="Test product",
                sort_order=2,
                is_active=True,
            ),
            product_images=(
                SimpleNamespace(
                    id=image_id,
                    image_url="https://cdn.example.com/products/pod-device/main.jpg",
                    sort_order=0,
                ),
            ),
        )
    )
    monkeypatch.setattr(
        admin_products_api,
        "create_standalone_product",
        create_standalone_product,
    )
    payload = build_create_product_payload()
    payload.pop("variant")
    payload["images"] = [payload["images"][0]]

    response = client.post(
        "/internal/admin/products",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=payload,
    )

    assert response.status_code == 201
    assert response.json()["variant"] is None
    assert response.json()["variant_images"] == []
    create_standalone_product.assert_awaited_once()
    db_session.commit.assert_awaited_once_with()


def test_create_product_rolls_back_duplicate_values(
    fake_product_creation: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, create = fake_product_creation
    create.side_effect = IntegrityError("INSERT", {}, Exception("duplicate"))

    response = client.post(
        "/internal/admin/products",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_create_product_payload(),
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Product slug or variant SKU already exists",
    }
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()
