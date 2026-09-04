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
from app.services.products import NewProductImage, NewProductVariant

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"

PRODUCT_ID = UUID("00000000-0000-0000-0000-000000000401")
VARIANT_ID = UUID("00000000-0000-0000-0000-000000000402")
IMAGE_ID = UUID("00000000-0000-0000-0000-000000000403")
ADMIN_ID = UUID("00000000-0000-0000-0000-000000000410")

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_admin_payload() -> dict[str, object]:
    return {
        "telegram_user_id": 1_000_000_002,
        "telegram_username": "mark_admin",
        "first_name": "Mark",
        "last_name": None,
        "language_code": "en",
    }


def build_variant_payload() -> dict[str, object]:
    return {
        "admin": build_admin_payload(),
        "sku": "POD-BERRY-001",
        "title": "Berry, 20 mg",
        "price_amount": 119900,
        "cost_amount": 75000,
        "stock_quantity": 8,
        "images": [
            {
                "image_url": ("https://cdn.example.com/variants/berry/main.jpg"),
            },
        ],
    }


@pytest.fixture
def fake_variant_creation(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    db_session = FakeDbSession()
    create_variant = AsyncMock(
        return_value=SimpleNamespace(
            variant=SimpleNamespace(
                id=VARIANT_ID,
                product_id=PRODUCT_ID,
                sku="POD-BERRY-001",
                title="Berry, 20 mg",
                price_amount=119900,
                cost_amount=75000,
                currency="EUR",
                stock_quantity=8,
                is_active=True,
            ),
            images=(
                SimpleNamespace(
                    id=IMAGE_ID,
                    image_url=("https://cdn.example.com/variants/berry/main.jpg"),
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
        "create_product_variant",
        create_variant,
    )
    monkeypatch.setattr(
        admin_products_api,
        "upsert_admin_user",
        AsyncMock(return_value=SimpleNamespace(id=ADMIN_ID)),
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, create_variant
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_create_product_variant_requires_internal_secret() -> None:
    response = client.post(
        f"/internal/admin/products/{PRODUCT_ID}/variants",
        json=build_variant_payload(),
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_create_product_variant_commits_and_returns_data(
    fake_variant_creation: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, create_variant = fake_variant_creation

    response = client.post(
        f"/internal/admin/products/{PRODUCT_ID}/variants",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_variant_payload(),
    )

    assert response.status_code == 201
    assert response.json() == {
        "variant": {
            "id": str(VARIANT_ID),
            "product_id": str(PRODUCT_ID),
            "sku": "POD-BERRY-001",
            "title": "Berry, 20 mg",
            "price_amount": 119900,
            "cost_amount": 75000,
            "currency": "EUR",
            "stock_quantity": 8,
            "is_active": True,
        },
        "images": [
            {
                "id": str(IMAGE_ID),
                "image_url": ("https://cdn.example.com/variants/berry/main.jpg"),
                "sort_order": 0,
            },
        ],
    }
    create_variant.assert_awaited_once_with(
        session=db_session,
        product_id=PRODUCT_ID,
        variant_data=NewProductVariant(
            sku="POD-BERRY-001",
            title="Berry, 20 mg",
            price_amount=119900,
            cost_amount=75000,
            stock_quantity=8,
            images=(
                NewProductImage(
                    image_url=("https://cdn.example.com/variants/berry/main.jpg"),
                ),
            ),
        ),
        actor_user_id=ADMIN_ID,
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_create_product_variant_returns_404_for_missing_product(
    fake_variant_creation: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, create_variant = fake_variant_creation
    create_variant.return_value = None

    response = client.post(
        f"/internal/admin/products/{PRODUCT_ID}/variants",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_variant_payload(),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Product not found"}
    db_session.commit.assert_not_awaited()


def test_create_product_variant_rejects_duplicate_sku(
    fake_variant_creation: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, create_variant = fake_variant_creation
    create_variant.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("duplicate"),
    )

    response = client.post(
        f"/internal/admin/products/{PRODUCT_ID}/variants",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_variant_payload(),
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Product variant SKU already exists",
    }
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()


def test_create_product_variant_rejects_missing_images(
    fake_variant_creation: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, create_variant = fake_variant_creation
    payload = build_variant_payload()
    payload["images"] = []

    response = client.post(
        f"/internal/admin/products/{PRODUCT_ID}/variants",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=payload,
    )

    assert response.status_code == 422
    create_variant.assert_not_awaited()
