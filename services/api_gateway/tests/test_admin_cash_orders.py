from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import admin_orders as admin_orders_api
from app.api import dependencies
from app.db.models.delivery import DeliveryMethodKind
from app.db.models.notification import NotificationEventType
from app.db.models.order import OrderPaymentMethod, OrderStatus
from app.db.models.payment import PaymentStatus
from app.db.session import get_db_session
from app.main import app
from app.services.cash_orders import (
    AdminOrderDecision,
    AdminOrderUnavailableError,
    PendingReviewOrderDetails,
)

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"
ORDER_ID = UUID("00000000-0000-0000-0000-000000000040")
PAYMENT_ID = UUID("00000000-0000-0000-0000-000000000080")
ADMIN_ID = UUID("00000000-0000-0000-0000-000000000001")
VARIANT_ID = UUID("00000000-0000-0000-0000-000000000030")
NOW = datetime(2030, 1, 1, 12, 0, tzinfo=UTC)

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def admin_payload() -> dict[str, object]:
    return {
        "admin": {
            "telegram_user_id": 123,
            "telegram_username": "mark_admin",
            "first_name": "Mark",
            "last_name": None,
            "language_code": "ru",
        },
    }


def build_decision(
    *,
    status: OrderStatus = OrderStatus.AWAITING_PAYMENT,
    payment_status: PaymentStatus = PaymentStatus.PENDING,
) -> AdminOrderDecision:
    return AdminOrderDecision(
        order=SimpleNamespace(
            id=ORDER_ID,
            status=status,
            payment_method=OrderPaymentMethod.CASH,
            currency="EUR",
            total_amount=262300,
            reservation_expires_at=NOW,
            created_at=NOW,
            accepted_by_user_id=ADMIN_ID,
            accepted_at=NOW,
            canceled_by_user_id=None,
            canceled_at=None,
            cancellation_reason=None,
        ),
        payment=SimpleNamespace(
            id=PAYMENT_ID,
            status=payment_status,
            provider="cash",
            amount=262300,
            currency="EUR",
            confirmed_by_user_id=(
                ADMIN_ID if payment_status is PaymentStatus.SUCCEEDED else None
            ),
            succeeded_at=(NOW if payment_status is PaymentStatus.SUCCEEDED else None),
        ),
        is_idempotent_replay=False,
    )


def build_pending_review_order() -> PendingReviewOrderDetails:
    return PendingReviewOrderDetails(
        order=SimpleNamespace(
            id=ORDER_ID,
            payment_method=OrderPaymentMethod.CASH,
            status=OrderStatus.PENDING_REVIEW,
            currency="EUR",
            total_amount=262300,
            reservation_expires_at=NOW,
            created_at=NOW,
        ),
        items=(
            SimpleNamespace(
                product_variant_id=VARIANT_ID,
                product_title="Pod device",
                variant_title="Mango, 20 mg",
                sku="POD-MANGO-20",
                quantity=2,
                unit_price_amount=129900,
                line_total_amount=259800,
                currency="EUR",
            ),
        ),
        delivery=SimpleNamespace(
            method_code="pickup-store",
            method_kind=DeliveryMethodKind.PICKUP,
            method_title="Store pickup",
            price_amount=2500,
            currency="EUR",
            pickup_point_code="store-1",
        ),
    )


@pytest.fixture
def fake_admin_orders(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock, AsyncMock]:
    db_session = FakeDbSession()
    upsert_admin = AsyncMock(return_value=SimpleNamespace(id=ADMIN_ID))
    list_orders = AsyncMock(return_value=(build_pending_review_order(),))
    accept = AsyncMock(return_value=build_decision())
    confirm_payment = AsyncMock(
        return_value=build_decision(
            status=OrderStatus.PAID,
            payment_status=PaymentStatus.SUCCEEDED,
        ),
    )
    enqueue_customer_notification = AsyncMock()
    db_session.enqueue_customer_notification = enqueue_customer_notification

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )
    monkeypatch.setattr(admin_orders_api, "upsert_admin_user", upsert_admin)
    monkeypatch.setattr(admin_orders_api, "get_pending_review_orders", list_orders)
    monkeypatch.setattr(admin_orders_api, "accept_order", accept)
    monkeypatch.setattr(
        admin_orders_api,
        "confirm_cash_payment",
        confirm_payment,
    )
    monkeypatch.setattr(
        admin_orders_api,
        "enqueue_customer_order_notification",
        enqueue_customer_notification,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, upsert_admin, list_orders, accept, confirm_payment
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_pending_review_orders_require_internal_secret(
    fake_admin_orders: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    _, _, list_orders, _, _ = fake_admin_orders

    response = client.get("/internal/admin/orders/pending-review")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}
    list_orders.assert_not_awaited()


def test_pending_review_orders_return_order_summaries(
    fake_admin_orders: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    _, _, list_orders, _, _ = fake_admin_orders

    response = client.get(
        "/internal/admin/orders/pending-review",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": str(ORDER_ID),
                "payment_method": "cash",
                "status": "pending_review",
                "currency": "EUR",
                "total_amount": 262300,
                "reservation_expires_at": "2030-01-01T12:00:00Z",
                "created_at": "2030-01-01T12:00:00Z",
                "items": [
                    {
                        "product_variant_id": str(VARIANT_ID),
                        "product_title": "Pod device",
                        "variant_title": "Mango, 20 mg",
                        "sku": "POD-MANGO-20",
                        "quantity": 2,
                        "unit_price_amount": 129900,
                        "line_total_amount": 259800,
                        "currency": "EUR",
                    },
                ],
                "delivery": {
                    "method_code": "pickup-store",
                    "method_kind": "pickup",
                    "method_title": "Store pickup",
                    "price_amount": 2500,
                    "currency": "EUR",
                    "pickup_point_code": "store-1",
                },
            },
        ],
    }
    list_orders.assert_awaited_once_with(session=ANY, limit=20)


def test_accept_order_starts_payment_stage(
    fake_admin_orders: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    db_session, upsert_admin, _, accept, _ = fake_admin_orders

    response = client.post(
        f"/internal/admin/orders/{ORDER_ID}/accept",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=admin_payload(),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "awaiting_payment"
    assert response.json()["payment"]["status"] == "pending"
    upsert_admin.assert_awaited_once()
    assert accept.await_args.kwargs["session"] is db_session
    assert accept.await_args.kwargs["order_id"] == ORDER_ID
    assert accept.await_args.kwargs["accepted_by_user_id"] == ADMIN_ID
    db_session.enqueue_customer_notification.assert_awaited_once_with(
        session=db_session,
        order=accept.return_value.order,
        event_type=NotificationEventType.ORDER_ACCEPTED,
    )
    db_session.commit.assert_awaited_once_with()


def test_confirm_cash_payment_marks_order_paid(
    fake_admin_orders: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    db_session, _, _, _, confirm_payment = fake_admin_orders

    response = client.post(
        f"/internal/admin/orders/{ORDER_ID}/cash/confirm-payment",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=admin_payload(),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "paid"
    assert response.json()["payment"]["status"] == "succeeded"
    assert confirm_payment.await_args.kwargs["confirmed_by_user_id"] == ADMIN_ID
    db_session.enqueue_customer_notification.assert_awaited_once_with(
        session=db_session,
        order=confirm_payment.return_value.order,
        event_type=NotificationEventType.ORDER_PAID,
    )
    db_session.commit.assert_awaited_once_with()


def test_accept_order_returns_conflict_without_committing(
    fake_admin_orders: tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock, AsyncMock],
) -> None:
    db_session, _, _, accept, _ = fake_admin_orders
    accept.side_effect = AdminOrderUnavailableError("Order is unavailable")

    response = client.post(
        f"/internal/admin/orders/{ORDER_ID}/accept",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=admin_payload(),
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Order is unavailable"}
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()
