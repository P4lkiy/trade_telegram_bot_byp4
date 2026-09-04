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
    ProductVariantStockQuantityError,
    ProductVariantUpdate,
)

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"

PRODUCT_ID = UUID("00000000-0000-0000-0000-000000000501")
VARIANT_ID = UUID("00000000-0000-0000-0000-000000000502")
ADMIN_ID = UUID("00000000-0000-0000-0000-000000000510")

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_admin_payload() -> dict[str, object]:
    return {
        "telegram_user_id": 1_000_000_003,
        "telegram_username": "mark_admin",
        "first_name": "Mark",
        "last_name": None,
        "language_code": "en",
    }


@pytest.fixture
def fake_variant_update(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    db_session = FakeDbSession()
    update_variant = AsyncMock(
        return_value=SimpleNamespace(
            id=VARIANT_ID,
            product_id=PRODUCT_ID,
            sku="POD-MANGO-001",
            title="Mango, 20 mg",
            price_amount=129900,
            cost_amount=80000,
            currency="EUR",
            stock_quantity=4,
            is_active=True,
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
        "update_product_variant",
        update_variant,
    )
    monkeypatch.setattr(
        admin_products_api,
        "upsert_admin_user",
        AsyncMock(return_value=SimpleNamespace(id=ADMIN_ID)),
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, update_variant
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_update_variant_requires_internal_secret() -> None:
    response = client.patch(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        json={"stock_quantity": 4},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_update_variant_commits_changes(
    fake_variant_update: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, update_variant = fake_variant_update

    response = client.patch(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={
            "admin": build_admin_payload(),
            "price_amount": 129900,
            "stock_quantity": 4,
            "stock_adjustment_reason": "inventory count",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": str(VARIANT_ID),
        "product_id": str(PRODUCT_ID),
        "sku": "POD-MANGO-001",
        "title": "Mango, 20 mg",
        "price_amount": 129900,
        "cost_amount": 80000,
        "currency": "EUR",
        "stock_quantity": 4,
        "is_active": True,
    }
    update_variant.assert_awaited_once_with(
        session=db_session,
        product_variant_id=VARIANT_ID,
        variant_update=ProductVariantUpdate(
            price_amount=129900,
            stock_quantity=4,
        ),
        actor_user_id=ADMIN_ID,
        stock_adjustment_reason="inventory count",
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_update_variant_rejects_empty_payload(
    fake_variant_update: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, update_variant = fake_variant_update

    response = client.patch(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={"admin": build_admin_payload()},
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "At least one field must be provided",
    }
    update_variant.assert_not_awaited()
    db_session.commit.assert_not_awaited()


def test_update_missing_variant_returns_404(
    fake_variant_update: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, update_variant = fake_variant_update
    update_variant.return_value = None

    response = client.patch(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={
            "admin": build_admin_payload(),
            "title": "Missing variant",
        },
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Product variant not found",
    }
    db_session.commit.assert_not_awaited()


def test_update_variant_rejects_stock_below_reserve(
    fake_variant_update: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, update_variant = fake_variant_update
    update_variant.side_effect = ProductVariantStockQuantityError()

    response = client.patch(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={
            "admin": build_admin_payload(),
            "stock_quantity": 1,
            "stock_adjustment_reason": "inventory count",
        },
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Stock quantity cannot be below reserved quantity",
    }
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()


def test_update_variant_requires_reason_for_stock_change(
    fake_variant_update: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, update_variant = fake_variant_update

    response = client.patch(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={
            "admin": build_admin_payload(),
            "stock_quantity": 5,
        },
    )

    assert response.status_code == 422
    update_variant.assert_not_awaited()


def test_update_variant_rejects_duplicate_sku(
    fake_variant_update: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, update_variant = fake_variant_update
    update_variant.side_effect = IntegrityError(
        "UPDATE",
        {},
        Exception("duplicate"),
    )

    response = client.patch(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={
            "admin": build_admin_payload(),
            "sku": "ALREADY-USED-SKU",
        },
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Product variant SKU already exists",
    }
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()


def test_update_variant_rejects_invalid_stock_quantity(
    fake_variant_update: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, update_variant = fake_variant_update

    response = client.patch(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={
            "admin": build_admin_payload(),
            "stock_quantity": -1,
            "stock_adjustment_reason": "inventory count",
        },
    )

    assert response.status_code == 422
    update_variant.assert_not_awaited()
