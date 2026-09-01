from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api import carts as carts_api
from app.api.dependencies import get_current_activated_user
from app.db.session import get_db_session
from app.main import app
from app.services.carts import (
    CartContents,
    CartItemDetails,
    CartItemQuantityError,
    CartItemUnavailableError,
)

client = TestClient(app)

USER_ID = UUID("00000000-0000-0000-0000-000000000010")
CART_ID = UUID("00000000-0000-0000-0000-000000000020")
VARIANT_ID = UUID("00000000-0000-0000-0000-000000000030")


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_cart_contents() -> CartContents:
    return CartContents(
        cart_id=CART_ID,
        items=(
            CartItemDetails(
                product_variant_id=VARIANT_ID,
                product_slug="pod-device",
                product_title="Pod device",
                variant_title="Mango, 20 mg",
                quantity=2,
                price_amount=129900,
                currency="EUR",
                line_total_amount=259800,
                available_quantity=5,
                is_available=True,
                image_url="https://cdn.example.com/mango.jpg",
            ),
        ),
    )


@pytest.fixture
def fake_cart_api(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock]:
    db_session = FakeDbSession()
    set_item_quantity = AsyncMock()
    get_contents = AsyncMock(return_value=build_cart_contents())
    clear = AsyncMock(return_value=True)

    async def override_get_current_activated_user():
        return SimpleNamespace(id=USER_ID)

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        carts_api,
        "set_cart_item_quantity",
        set_item_quantity,
    )
    monkeypatch.setattr(
        carts_api,
        "get_cart_contents",
        get_contents,
    )
    monkeypatch.setattr(carts_api, "clear_cart", clear)

    app.dependency_overrides[get_current_activated_user] = (
        override_get_current_activated_user
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, set_item_quantity, get_contents, clear
    finally:
        app.dependency_overrides.pop(
            get_current_activated_user,
            None,
        )
        app.dependency_overrides.pop(get_db_session, None)


def test_cart_requires_miniapp_session() -> None:
    response = client.get("/cart")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_get_cart_returns_current_client_data(
    fake_cart_api: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    db_session, _, get_contents, _ = fake_cart_api

    response = client.get("/cart")

    assert response.status_code == 200
    assert response.json() == {
        "cart_id": str(CART_ID),
        "items": [
            {
                "product_variant_id": str(VARIANT_ID),
                "product_slug": "pod-device",
                "product_title": "Pod device",
                "variant_title": "Mango, 20 mg",
                "quantity": 2,
                "price_amount": 129900,
                "currency": "EUR",
                "line_total_amount": 259800,
                "available_quantity": 5,
                "is_available": True,
                "image_url": "https://cdn.example.com/mango.jpg",
            },
        ],
    }
    get_contents.assert_awaited_once_with(
        session=db_session,
        user_id=USER_ID,
    )


def test_set_cart_item_quantity_commits_changes(
    fake_cart_api: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    db_session, set_item_quantity, get_contents, _ = fake_cart_api

    response = client.put(
        f"/cart/items/{VARIANT_ID}",
        json={"quantity": 2},
    )

    assert response.status_code == 200
    set_item_quantity.assert_awaited_once_with(
        session=db_session,
        user_id=USER_ID,
        product_variant_id=VARIANT_ID,
        quantity=2,
    )
    get_contents.assert_awaited_once_with(
        session=db_session,
        user_id=USER_ID,
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_set_cart_item_rejects_unavailable_variant(
    fake_cart_api: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    db_session, set_item_quantity, _, _ = fake_cart_api
    set_item_quantity.side_effect = CartItemUnavailableError()

    response = client.put(
        f"/cart/items/{VARIANT_ID}",
        json={"quantity": 1},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Product variant is unavailable",
    }
    db_session.rollback.assert_awaited_once_with()
    db_session.commit.assert_not_awaited()


def test_set_cart_item_rejects_quantity_above_available_quantity(
    fake_cart_api: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    _, set_item_quantity, _, _ = fake_cart_api
    set_item_quantity.side_effect = CartItemQuantityError()

    response = client.put(
        f"/cart/items/{VARIANT_ID}",
        json={"quantity": 10},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Requested quantity exceeds available stock",
    }


def test_set_cart_item_rejects_negative_quantity(
    fake_cart_api: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    _, set_item_quantity, _, _ = fake_cart_api

    response = client.put(
        f"/cart/items/{VARIANT_ID}",
        json={"quantity": -1},
    )

    assert response.status_code == 422
    set_item_quantity.assert_not_awaited()


def test_clear_cart_commits_and_returns_no_content(
    fake_cart_api: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    db_session, _, _, clear = fake_cart_api

    response = client.delete("/cart")

    assert response.status_code == 204
    assert response.content == b""
    clear.assert_awaited_once_with(
        session=db_session,
        user_id=USER_ID,
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_cart_database_failure_returns_503(
    fake_cart_api: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    db_session, _, get_contents, _ = fake_cart_api
    get_contents.side_effect = SQLAlchemyError("Database unavailable")

    response = client.get("/cart")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Service temporarily unavailable",
    }
    db_session.rollback.assert_awaited_once_with()
