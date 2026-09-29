from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from app.api import admin_products as admin_products_api
from app.api import dependencies
from app.db.session import get_db_session
from app.main import app
from app.services.products import (
    AdminProduct,
    AdminProductImage,
    AdminProductVariant,
)

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"

PRODUCT_ID = UUID("00000000-0000-0000-0000-000000000101")
VARIANT_ID = UUID("00000000-0000-0000-0000-000000000102")
PRODUCT_IMAGE_ID = UUID("00000000-0000-0000-0000-000000000103")
VARIANT_IMAGE_ID = UUID("00000000-0000-0000-0000-000000000104")

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.rollback = AsyncMock()
        self.scalar = AsyncMock(return_value=PRODUCT_ID)


def build_admin_product() -> AdminProduct:
    return AdminProduct(
        id=PRODUCT_ID,
        slug="pod-device",
        title="Pod device",
        description="Internal product details",
        sort_order=2,
        is_active=False,
        images=(
            AdminProductImage(
                id=PRODUCT_IMAGE_ID,
                image_url="https://cdn.example.com/products/pod.jpg",
                sort_order=0,
            ),
        ),
        variants=(
            AdminProductVariant(
                id=VARIANT_ID,
                product_id=PRODUCT_ID,
                sku="POD-001",
                title="Mango, 20 mg",
                price_amount=129900,
                cost_amount=80000,
                currency="EUR",
                stock_quantity=5,
                reserved_quantity=2,
                available_quantity=3,
                is_active=True,
                images=(
                    AdminProductImage(
                        id=VARIANT_IMAGE_ID,
                        image_url=("https://cdn.example.com/variants/mango.jpg"),
                        sort_order=0,
                    ),
                ),
            ),
        ),
    )


@pytest.fixture
def fake_admin_product_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock]:
    db_session = FakeDbSession()
    list_products = AsyncMock(
        return_value=(build_admin_product(),),
    )
    get_product = AsyncMock(
        return_value=build_admin_product(),
    )
    get_variant = AsyncMock(return_value=build_admin_product().variants[0])

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )
    monkeypatch.setattr(
        admin_products_api,
        "list_admin_products",
        list_products,
    )
    monkeypatch.setattr(
        admin_products_api,
        "get_admin_product_by_id",
        get_product,
    )
    monkeypatch.setattr(
        admin_products_api,
        "get_admin_product_variant_by_id",
        get_variant,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, list_products, get_product, get_variant
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_admin_product_list_requires_internal_secret() -> None:
    response = client.get("/internal/admin/products")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_get_product_by_slug_supports_creation_reconciliation(
    fake_admin_product_queries: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    db_session, _, get_product, _ = fake_admin_product_queries

    response = client.get(
        "/internal/admin/products/by-slug/pod-device",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(PRODUCT_ID)
    db_session.scalar.assert_awaited_once()
    get_product.assert_awaited_once_with(db_session, PRODUCT_ID)


def test_get_variant_by_sku_supports_creation_reconciliation(
    fake_admin_product_queries: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    db_session, _, _, get_variant = fake_admin_product_queries
    db_session.scalar.return_value = VARIANT_ID

    response = client.get(
        "/internal/admin/products/variants/by-sku/POD-001",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(VARIANT_ID)
    get_variant.assert_awaited_once_with(db_session, VARIANT_ID)


def test_admin_product_list_returns_internal_data(
    fake_admin_product_queries: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, list_products, _, _ = fake_admin_product_queries

    response = client.get(
        "/internal/admin/products",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        params={"limit": 10, "offset": 5},
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": str(PRODUCT_ID),
                "slug": "pod-device",
                "title": "Pod device",
                "description": "Internal product details",
                "sort_order": 2,
                "is_active": False,
                "images": [
                    {
                        "id": str(PRODUCT_IMAGE_ID),
                        "image_url": ("https://cdn.example.com/products/pod.jpg"),
                        "sort_order": 0,
                    },
                ],
                "variants": [
                    {
                        "id": str(VARIANT_ID),
                        "product_id": str(PRODUCT_ID),
                        "sku": "POD-001",
                        "title": "Mango, 20 mg",
                        "price_amount": 129900,
                        "cost_amount": 80000,
                        "currency": "EUR",
                        "stock_quantity": 5,
                        "reserved_quantity": 2,
                        "available_quantity": 3,
                        "is_active": True,
                        "images": [
                            {
                                "id": str(VARIANT_IMAGE_ID),
                                "image_url": (
                                    "https://cdn.example.com/variants/mango.jpg"
                                ),
                                "sort_order": 0,
                            },
                        ],
                    },
                ],
            },
        ],
        "limit": 10,
        "offset": 5,
    }
    list_products.assert_awaited_once_with(
        session=db_session,
        limit=10,
        offset=5,
        recent_first=False,
        is_active=None,
        search=None,
    )


def test_admin_product_list_passes_recent_first_to_service(
    fake_admin_product_queries: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, list_products, _, _ = fake_admin_product_queries

    response = client.get(
        "/internal/admin/products",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        params={"limit": 10, "recent_first": "true"},
    )

    assert response.status_code == 200
    list_products.assert_awaited_once_with(
        session=db_session,
        limit=10,
        offset=0,
        recent_first=True,
        is_active=None,
        search=None,
    )


def test_admin_product_list_filters_before_pagination(
    fake_admin_product_queries: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    db_session, list_products, _, _ = fake_admin_product_queries
    response = client.get(
        "/internal/admin/products",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        params={"is_active": "false", "search": "Book", "offset": 10},
    )
    assert response.status_code == 200
    list_products.assert_awaited_once_with(
        session=db_session,
        limit=20,
        offset=10,
        recent_first=False,
        is_active=False,
        search="Book",
    )


def test_get_admin_product_by_id(
    fake_admin_product_queries: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, _, get_product, _ = fake_admin_product_queries

    response = client.get(
        f"/internal/admin/products/{PRODUCT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 200
    assert response.json()["variants"][0]["cost_amount"] == 80000
    assert response.json()["variants"][0]["reserved_quantity"] == 2
    get_product.assert_awaited_once_with(
        session=db_session,
        product_id=PRODUCT_ID,
    )


def test_get_missing_admin_product_returns_404(
    fake_admin_product_queries: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    _, _, get_product, _ = fake_admin_product_queries
    get_product.return_value = None

    response = client.get(
        f"/internal/admin/products/{PRODUCT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Product not found"}


def test_get_admin_product_variant_by_id(
    fake_admin_product_queries: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, _, _, get_variant = fake_admin_product_queries

    response = client.get(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": str(VARIANT_ID),
        "product_id": str(PRODUCT_ID),
        "sku": "POD-001",
        "title": "Mango, 20 mg",
        "price_amount": 129900,
        "cost_amount": 80000,
        "currency": "EUR",
        "stock_quantity": 5,
        "reserved_quantity": 2,
        "available_quantity": 3,
        "is_active": True,
        "images": [
            {
                "id": str(VARIANT_IMAGE_ID),
                "image_url": "https://cdn.example.com/variants/mango.jpg",
                "sort_order": 0,
            }
        ],
    }
    get_variant.assert_awaited_once_with(
        session=db_session,
        product_variant_id=VARIANT_ID,
    )


def test_admin_product_list_database_failure_returns_503(
    fake_admin_product_queries: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, list_products, _, _ = fake_admin_product_queries
    list_products.side_effect = SQLAlchemyError("Database unavailable")

    response = client.get(
        "/internal/admin/products",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Service temporarily unavailable",
    }
    db_session.rollback.assert_awaited_once_with()


def test_admin_product_list_rejects_invalid_pagination(
    fake_admin_product_queries: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    _, list_products, _, _ = fake_admin_product_queries

    response = client.get(
        "/internal/admin/products",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        params={"limit": 101},
    )

    assert response.status_code == 422
    list_products.assert_not_awaited()
