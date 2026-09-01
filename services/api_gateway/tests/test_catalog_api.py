from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api import catalog as catalog_api
from app.api.dependencies import get_current_activated_user
from app.db.session import get_db_session
from app.main import app
from app.services.catalog import (
    CatalogImage,
    CatalogProduct,
    CatalogVariant,
)

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.rollback = AsyncMock()


def build_catalog_product() -> CatalogProduct:
    return CatalogProduct(
        id=UUID("00000000-0000-0000-0000-000000000001"),
        slug="pod-device",
        title="Pod device",
        description="Test product",
        is_available=False,
        images=(
            CatalogImage(
                image_url="https://cdn.example.com/products/pod/main.jpg",
                sort_order=0,
            ),
        ),
        variants=(
            CatalogVariant(
                id=UUID("00000000-0000-0000-0000-000000000002"),
                title="Mango, 20 mg",
                price_amount=129900,
                currency="EUR",
                available_quantity=0,
                is_active=True,
                is_available=False,
                images=(
                    CatalogImage(
                        image_url=("https://cdn.example.com/variants/pod/mango.jpg"),
                        sort_order=0,
                    ),
                ),
            ),
        ),
    )


@pytest.fixture
def fake_catalog_service(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock]:
    db_session = FakeDbSession()
    list_products = AsyncMock(
        return_value=(build_catalog_product(),),
    )
    get_product = AsyncMock(
        return_value=build_catalog_product(),
    )

    async def override_get_current_activated_user():
        return SimpleNamespace(telegram_user_id=123)

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        catalog_api,
        "list_catalog_products",
        list_products,
    )
    monkeypatch.setattr(
        catalog_api,
        "get_catalog_product_by_slug",
        get_product,
    )
    app.dependency_overrides[get_current_activated_user] = (
        override_get_current_activated_user
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, list_products, get_product
    finally:
        app.dependency_overrides.pop(
            get_current_activated_user,
            None,
        )
        app.dependency_overrides.pop(get_db_session, None)


def test_catalog_requires_miniapp_session() -> None:
    response = client.get("/catalog/products")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_list_catalog_products_returns_safe_client_data(
    fake_catalog_service: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    db_session, list_products, _ = fake_catalog_service

    response = client.get(
        "/catalog/products",
        params={"limit": 10, "offset": 5},
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": "00000000-0000-0000-0000-000000000001",
                "slug": "pod-device",
                "title": "Pod device",
                "description": "Test product",
                "is_available": False,
                "images": [
                    {
                        "image_url": ("https://cdn.example.com/products/pod/main.jpg"),
                        "sort_order": 0,
                    },
                ],
                "variants": [
                    {
                        "id": "00000000-0000-0000-0000-000000000002",
                        "title": "Mango, 20 mg",
                        "price_amount": 129900,
                        "currency": "EUR",
                        "available_quantity": 0,
                        "is_active": True,
                        "is_available": False,
                        "images": [
                            {
                                "image_url": (
                                    "https://cdn.example.com/variants/pod/mango.jpg"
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
    )


def test_get_catalog_product_by_slug(
    fake_catalog_service: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    _, _, get_product = fake_catalog_service

    response = client.get("/catalog/products/pod-device")

    assert response.status_code == 200
    assert response.json()["slug"] == "pod-device"
    assert "cost_amount" not in response.json()["variants"][0]
    assert "sku" not in response.json()["variants"][0]
    assert "stock_quantity" not in response.json()["variants"][0]
    get_product.assert_awaited_once()
    assert get_product.await_args.kwargs["slug"] == "pod-device"


def test_missing_catalog_product_returns_404(
    fake_catalog_service: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    _, _, get_product = fake_catalog_service
    get_product.return_value = None

    response = client.get("/catalog/products/missing-product")

    assert response.status_code == 404
    assert response.json() == {"detail": "Product not found"}


def test_catalog_database_failure_returns_503(
    fake_catalog_service: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    db_session, list_products, _ = fake_catalog_service
    list_products.side_effect = SQLAlchemyError("Database unavailable")

    response = client.get("/catalog/products")

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    db_session.rollback.assert_awaited_once_with()


def test_catalog_rejects_invalid_pagination(
    fake_catalog_service: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    _, list_products, _ = fake_catalog_service

    response = client.get(
        "/catalog/products",
        params={"limit": 101},
    )

    assert response.status_code == 422
    list_products.assert_not_awaited()
