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
from app.services.products import (
    AdminProduct,
    AdminProductImage,
    AdminProductVariant,
    ProductUpdate,
)

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"

PRODUCT_ID = UUID("00000000-0000-0000-0000-000000000201")
VARIANT_ID = UUID("00000000-0000-0000-0000-000000000202")
IMAGE_ID = UUID("00000000-0000-0000-0000-000000000203")

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_admin_product() -> AdminProduct:
    return AdminProduct(
        id=PRODUCT_ID,
        slug="pod-device",
        title="Updated pod device",
        description="Original description",
        sort_order=2,
        is_active=True,
        images=(
            AdminProductImage(
                id=IMAGE_ID,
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
                reserved_quantity=1,
                available_quantity=4,
                is_active=True,
                images=(),
            ),
        ),
    )


@pytest.fixture
def fake_admin_product_update(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock]:
    db_session = FakeDbSession()
    update = AsyncMock(
        return_value=SimpleNamespace(id=PRODUCT_ID),
    )
    get_product = AsyncMock(
        return_value=build_admin_product(),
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
        "update_product",
        update,
    )
    monkeypatch.setattr(
        admin_products_api,
        "get_admin_product_by_id",
        get_product,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, update, get_product
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_update_product_requires_internal_secret() -> None:
    response = client.patch(
        f"/internal/admin/products/{PRODUCT_ID}",
        json={"title": "Updated pod device"},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_update_product_updates_only_sent_fields(
    fake_admin_product_update: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, update, get_product = fake_admin_product_update

    response = client.patch(
        f"/internal/admin/products/{PRODUCT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={"title": "Updated pod device"},
    )

    assert response.status_code == 200
    assert response.json()["title"] == "Updated pod device"
    assert response.json()["variants"][0]["reserved_quantity"] == 1
    update.assert_awaited_once_with(
        session=db_session,
        product_id=PRODUCT_ID,
        product_update=ProductUpdate(
            title="Updated pod device",
            description_is_set=False,
        ),
    )
    get_product.assert_awaited_once_with(
        session=db_session,
        product_id=PRODUCT_ID,
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_update_product_can_clear_description(
    fake_admin_product_update: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, update, _ = fake_admin_product_update

    response = client.patch(
        f"/internal/admin/products/{PRODUCT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={"description": None},
    )

    assert response.status_code == 200
    update.assert_awaited_once_with(
        session=db_session,
        product_id=PRODUCT_ID,
        product_update=ProductUpdate(
            description=None,
            description_is_set=True,
        ),
    )
    db_session.commit.assert_awaited_once_with()


def test_update_product_rejects_empty_payload(
    fake_admin_product_update: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, update, _ = fake_admin_product_update

    response = client.patch(
        f"/internal/admin/products/{PRODUCT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={},
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "At least one field must be provided",
    }
    update.assert_not_awaited()
    db_session.commit.assert_not_awaited()


def test_update_missing_product_returns_404(
    fake_admin_product_update: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, update, _ = fake_admin_product_update
    update.return_value = None

    response = client.patch(
        f"/internal/admin/products/{PRODUCT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={"is_active": False},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Product not found"}
    db_session.commit.assert_not_awaited()


def test_update_product_duplicate_slug_returns_409(
    fake_admin_product_update: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, update, _ = fake_admin_product_update
    update.side_effect = IntegrityError(
        "UPDATE",
        {},
        Exception("duplicate"),
    )

    response = client.patch(
        f"/internal/admin/products/{PRODUCT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={"slug": "already-used-slug"},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Product slug already exists",
    }
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()
