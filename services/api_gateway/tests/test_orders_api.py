from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api import orders as orders_api
from app.api.dependencies import get_current_activated_user
from app.core.config import settings
from app.db.models.delivery import DeliveryMethodKind, DeliveryStatus
from app.db.models.notification import NotificationEventType
from app.db.models.order import OrderPaymentMethod, OrderStatus
from app.db.session import get_db_session
from app.main import app
from app.services.orders import (
    CheckoutCartEmptyError,
    CheckoutDeliveryDetails,
    CheckoutItemQuantityError,
    CheckoutResult,
)

client = TestClient(app)

USER_ID = UUID("00000000-0000-0000-0000-000000000010")
ORDER_ID = UUID("00000000-0000-0000-0000-000000000040")
DELIVERY_ID = UUID("00000000-0000-0000-0000-000000000050")
DELIVERY_METHOD_ID = UUID("00000000-0000-0000-0000-000000000060")
VARIANT_ID = UUID("00000000-0000-0000-0000-000000000030")
IDEMPOTENCY_KEY = UUID("00000000-0000-0000-0000-000000000070")
RESERVATION_EXPIRES_AT = datetime(2030, 1, 1, 12, 0, tzinfo=UTC)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_checkout_result(
    is_idempotent_replay: bool = False,
) -> CheckoutResult:
    return CheckoutResult(
        order=SimpleNamespace(
            id=ORDER_ID,
            status=OrderStatus.PENDING_REVIEW,
            payment_method=OrderPaymentMethod.CASH,
            currency="EUR",
            items_total_amount=259800,
            delivery_amount=2500,
            total_amount=262300,
            reservation_expires_at=RESERVATION_EXPIRES_AT,
            created_at=RESERVATION_EXPIRES_AT,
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
            id=DELIVERY_ID,
            method_code="pickup-store",
            method_kind=DeliveryMethodKind.PICKUP,
            method_title="Store pickup",
            status=DeliveryStatus.PENDING,
            price_amount=2500,
            currency="EUR",
            pickup_point_code="store-1",
        ),
        is_idempotent_replay=is_idempotent_replay,
    )


@pytest.fixture
def fake_orders_api(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    db_session = FakeDbSession()
    checkout = AsyncMock(return_value=build_checkout_result())
    enqueue_admin_notifications = AsyncMock()
    db_session.enqueue_admin_notifications = enqueue_admin_notifications

    async def override_get_current_activated_user():
        return SimpleNamespace(id=USER_ID)

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(orders_api, "checkout_cart", checkout)
    monkeypatch.setattr(
        orders_api,
        "enqueue_admin_order_notifications",
        enqueue_admin_notifications,
    )
    monkeypatch.setattr(orders_api.settings, "delivery_pii_encryption_key", None)
    app.dependency_overrides[get_current_activated_user] = (
        override_get_current_activated_user
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, checkout
    finally:
        app.dependency_overrides.pop(get_current_activated_user, None)
        app.dependency_overrides.pop(get_db_session, None)


def checkout_headers() -> dict[str, str]:
    return {"Idempotency-Key": str(IDEMPOTENCY_KEY)}


def checkout_payload() -> dict[str, object]:
    return {
        "delivery_method_id": str(DELIVERY_METHOD_ID),
        "delivery": {"pickup_point_code": "store-1"},
        "payment_method": "cash",
    }


def test_checkout_requires_miniapp_session() -> None:
    response = client.post(
        "/orders/checkout",
        headers=checkout_headers(),
        json=checkout_payload(),
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_checkout_creates_order(
    fake_orders_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, checkout = fake_orders_api

    response = client.post(
        "/orders/checkout",
        headers=checkout_headers(),
        json=checkout_payload(),
    )

    assert response.status_code == 201
    assert response.json() == {
        "id": str(ORDER_ID),
        "status": "pending_review",
        "payment_method": "cash",
        "currency": "EUR",
        "items_total_amount": 259800,
        "delivery_amount": 2500,
        "total_amount": 262300,
        "reservation_expires_at": "2030-01-01T12:00:00Z",
        "created_at": "2030-01-01T12:00:00Z",
        "items": [
            {
                "product_variant_id": str(VARIANT_ID),
                "product_title": "Pod device",
                "variant_title": "Mango, 20 mg",
                "quantity": 2,
                "unit_price_amount": 129900,
                "line_total_amount": 259800,
                "currency": "EUR",
            },
        ],
        "delivery": {
            "id": str(DELIVERY_ID),
            "method_code": "pickup-store",
            "method_kind": "pickup",
            "method_title": "Store pickup",
            "status": "pending",
            "price_amount": 2500,
            "currency": "EUR",
            "pickup_point_code": "store-1",
        },
    }
    checkout.assert_awaited_once_with(
        session=db_session,
        user_id=USER_ID,
        delivery_method_id=DELIVERY_METHOD_ID,
        idempotency_key=IDEMPOTENCY_KEY,
        reservation_ttl_seconds=settings.order_reservation_ttl_seconds,
        delivery_details=CheckoutDeliveryDetails(pickup_point_code="store-1"),
        delivery_pii_encryption_key=None,
        payment_method=OrderPaymentMethod.CASH,
        cash_reservation_ttl_seconds=settings.cash_order_reservation_ttl_seconds,
    )
    db_session.enqueue_admin_notifications.assert_awaited_once_with(
        session=db_session,
        order=checkout.return_value.order,
        event_type=NotificationEventType.ORDER_PENDING_REVIEW,
        admin_telegram_user_ids=settings.admin_telegram_user_ids,
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_checkout_returns_existing_order_for_an_idempotent_replay(
    fake_orders_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, checkout = fake_orders_api
    checkout.return_value = build_checkout_result(is_idempotent_replay=True)

    response = client.post(
        "/orders/checkout",
        headers=checkout_headers(),
        json=checkout_payload(),
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(ORDER_ID)
    db_session.enqueue_admin_notifications.assert_not_awaited()
    db_session.commit.assert_awaited_once_with()


def test_checkout_rejects_an_empty_cart(
    fake_orders_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, checkout = fake_orders_api
    checkout.side_effect = CheckoutCartEmptyError()

    response = client.post(
        "/orders/checkout",
        headers=checkout_headers(),
        json=checkout_payload(),
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Cart is empty"}
    db_session.rollback.assert_awaited_once_with()
    db_session.commit.assert_not_awaited()


def test_checkout_rejects_unavailable_cart_items(
    fake_orders_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, checkout = fake_orders_api
    checkout.side_effect = CheckoutItemQuantityError()

    response = client.post(
        "/orders/checkout",
        headers=checkout_headers(),
        json=checkout_payload(),
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Cart contains unavailable items"}


def test_checkout_requires_an_idempotency_key(
    fake_orders_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, checkout = fake_orders_api

    response = client.post(
        "/orders/checkout",
        json=checkout_payload(),
    )

    assert response.status_code == 422
    checkout.assert_not_awaited()


def test_checkout_database_failure_returns_503(
    fake_orders_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, checkout = fake_orders_api
    checkout.side_effect = SQLAlchemyError("Database unavailable")

    response = client.post(
        "/orders/checkout",
        headers=checkout_headers(),
        json=checkout_payload(),
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    db_session.rollback.assert_awaited_once_with()
    db_session.commit.assert_not_awaited()
