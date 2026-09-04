from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api import order_history as order_history_api
from app.api.dependencies import get_current_activated_user
from app.db.models.delivery import DeliveryMethodKind, DeliveryStatus
from app.db.models.order import OrderPaymentMethod, OrderStatus
from app.db.models.payment import PaymentStatus
from app.db.session import get_db_session
from app.main import app
from app.services.order_history import CustomerOrderDetails

client = TestClient(app)

USER_ID = UUID("00000000-0000-0000-0000-000000000010")
ORDER_ID = UUID("00000000-0000-0000-0000-000000000040")
PAYMENT_ID = UUID("00000000-0000-0000-0000-000000000080")
VARIANT_ID = UUID("00000000-0000-0000-0000-000000000030")
NOW = datetime(2030, 1, 1, 12, 0, tzinfo=UTC)


class FakeDbSession:
    def __init__(self) -> None:
        self.rollback = AsyncMock()


def build_order_details() -> CustomerOrderDetails:
    return CustomerOrderDetails(
        order=SimpleNamespace(
            id=ORDER_ID,
            status=OrderStatus.PENDING_PAYMENT,
            payment_method=OrderPaymentMethod.CRYPTO,
            currency="EUR",
            items_total_amount=259800,
            delivery_amount=2500,
            total_amount=262300,
            reservation_expires_at=NOW,
            created_at=NOW,
        ),
        items=(
            SimpleNamespace(
                product_variant_id=VARIANT_ID,
                product_title="Pod device",
                variant_title="Mango, 20 mg",
                quantity=2,
                unit_price_amount=129900,
                line_total_amount=259800,
                currency="EUR",
            ),
        ),
        delivery=SimpleNamespace(
            method_code="courier",
            method_kind=DeliveryMethodKind.COURIER,
            method_title="Courier delivery",
            status=DeliveryStatus.PENDING,
            price_amount=2500,
            currency="EUR",
            pickup_point_code=None,
            tracking_number=None,
            recipient_name_encrypted="not-for-response",
            recipient_phone_encrypted="not-for-response",
            address_encrypted="not-for-response",
        ),
        payment=SimpleNamespace(
            id=PAYMENT_ID,
            status=PaymentStatus.PENDING,
            amount=262300,
            currency="EUR",
            payment_url="https://payments.example.test/mock/payment-1",
        ),
    )


@pytest.fixture
def fake_order_history_api(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock]:
    db_session = FakeDbSession()
    list_orders = AsyncMock(return_value=(build_order_details(),))
    get_order = AsyncMock(return_value=build_order_details())

    async def override_get_current_activated_user():
        return SimpleNamespace(id=USER_ID)

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(order_history_api, "get_customer_orders", list_orders)
    monkeypatch.setattr(order_history_api, "get_customer_order_by_id", get_order)
    app.dependency_overrides[get_current_activated_user] = (
        override_get_current_activated_user
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, list_orders, get_order
    finally:
        app.dependency_overrides.pop(get_current_activated_user, None)
        app.dependency_overrides.pop(get_db_session, None)


def test_order_history_requires_miniapp_session() -> None:
    response = client.get("/orders")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_list_current_user_orders_returns_safe_data(
    fake_order_history_api: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    _, list_orders, _ = fake_order_history_api

    response = client.get("/orders", params={"limit": 10, "offset": 5})

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": str(ORDER_ID),
                "status": "pending_payment",
                "payment_method": "crypto",
                "currency": "EUR",
                "items_total_amount": 259800,
                "delivery_amount": 2500,
                "total_amount": 262300,
                "reservation_expires_at": "2030-01-01T12:00:00Z",
                "created_at": "2030-01-01T12:00:00Z",
                "delivery": {
                    "method_code": "courier",
                    "method_kind": "courier",
                    "method_title": "Courier delivery",
                    "status": "pending",
                    "price_amount": 2500,
                    "currency": "EUR",
                    "pickup_point_code": None,
                    "tracking_number": None,
                },
                "payment": {
                    "id": str(PAYMENT_ID),
                    "status": "pending",
                    "amount": 262300,
                    "currency": "EUR",
                    "payment_url": ("https://payments.example.test/mock/payment-1"),
                },
            },
        ],
        "limit": 10,
        "offset": 5,
    }
    assert "recipient_name_encrypted" not in response.text
    assert "recipient_phone_encrypted" not in response.text
    assert "address_encrypted" not in response.text
    assert "not-for-response" not in response.text
    list_orders.assert_awaited_once_with(
        session=ANY,
        user_id=USER_ID,
        limit=10,
        offset=5,
    )


def test_get_current_user_order_returns_items(
    fake_order_history_api: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    _, _, get_order = fake_order_history_api

    response = client.get(f"/orders/{ORDER_ID}")

    assert response.status_code == 200
    assert response.json()["items"] == [
        {
            "product_variant_id": str(VARIANT_ID),
            "product_title": "Pod device",
            "variant_title": "Mango, 20 mg",
            "quantity": 2,
            "unit_price_amount": 129900,
            "line_total_amount": 259800,
            "currency": "EUR",
        },
    ]
    get_order.assert_awaited_once_with(
        session=ANY,
        user_id=USER_ID,
        order_id=ORDER_ID,
    )


def test_get_current_user_order_returns_404_for_missing_order(
    fake_order_history_api: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    _, _, get_order = fake_order_history_api
    get_order.return_value = None

    response = client.get(f"/orders/{ORDER_ID}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Order not found"}


def test_order_history_returns_503_for_database_failure(
    fake_order_history_api: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    db_session, list_orders, _ = fake_order_history_api
    list_orders.side_effect = SQLAlchemyError("Database unavailable")

    response = client.get("/orders")

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    db_session.rollback.assert_awaited_once_with()


def test_order_history_rejects_invalid_pagination(
    fake_order_history_api: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    _, list_orders, _ = fake_order_history_api

    response = client.get("/orders", params={"limit": 101})

    assert response.status_code == 422
    list_orders.assert_not_awaited()
