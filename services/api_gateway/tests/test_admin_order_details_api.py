from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock
from uuid import UUID

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import admin_orders as admin_orders_api
from app.api import dependencies
from app.db.models.delivery import DeliveryMethodKind, DeliveryStatus
from app.db.models.notification import NotificationEventType
from app.db.models.order import OrderPaymentMethod, OrderStatus
from app.db.models.payment import PaymentStatus
from app.db.session import get_db_session
from app.main import app
from app.security.delivery_pii import encrypt_delivery_pii
from app.services.order_fulfillment import AdminOrderDetails, DeliveryStatusUpdate

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"
ORDER_ID = UUID("00000000-0000-0000-0000-000000000040")
PAYMENT_ID = UUID("00000000-0000-0000-0000-000000000080")
ADMIN_ID = UUID("00000000-0000-0000-0000-000000000001")
USER_ID = UUID("00000000-0000-0000-0000-000000000010")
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


def build_order_details(
    *,
    encryption_key: str | None = None,
) -> AdminOrderDetails:
    def encrypt(value: str) -> str:
        if encryption_key is None:
            return f"encrypted-{value}"

        return encrypt_delivery_pii(value=value, encryption_key=encryption_key)

    return AdminOrderDetails(
        order=SimpleNamespace(
            id=ORDER_ID,
            user_id=USER_ID,
            status=OrderStatus.PAID,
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
            method_code="courier",
            method_kind=DeliveryMethodKind.COURIER,
            method_title="Courier delivery",
            status=DeliveryStatus.PENDING,
            price_amount=2500,
            currency="EUR",
            pickup_point_code=None,
            tracking_number=None,
            shipped_at=None,
            delivered_at=None,
            updated_by_user_id=None,
            recipient_name_encrypted=encrypt("Anna Customer"),
            recipient_phone_encrypted=encrypt("+49123456789"),
            address_encrypted=encrypt("Main street 1"),
        ),
        payment=SimpleNamespace(
            id=PAYMENT_ID,
            status=PaymentStatus.SUCCEEDED,
            provider="cash",
            amount=262300,
            currency="EUR",
            confirmed_by_user_id=ADMIN_ID,
            succeeded_at=NOW,
        ),
    )


@pytest.fixture
def fake_admin_order_details(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock]:
    db_session = FakeDbSession()
    get_details = AsyncMock(return_value=build_order_details())
    update_delivery = AsyncMock(
        return_value=DeliveryStatusUpdate(
            order=SimpleNamespace(
                id=ORDER_ID,
                user_id=USER_ID,
                status=OrderStatus.PAID,
            ),
            delivery=SimpleNamespace(
                status=DeliveryStatus.READY,
                tracking_number=None,
                shipped_at=None,
                delivered_at=None,
                updated_by_user_id=ADMIN_ID,
            ),
            is_idempotent_replay=False,
            status_changed=True,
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
    monkeypatch.setattr(admin_orders_api, "get_admin_order_details", get_details)
    monkeypatch.setattr(admin_orders_api, "update_delivery_status", update_delivery)
    monkeypatch.setattr(
        admin_orders_api,
        "enqueue_customer_order_notification",
        enqueue_customer_notification,
    )
    monkeypatch.setattr(
        admin_orders_api,
        "upsert_admin_user",
        AsyncMock(return_value=SimpleNamespace(id=ADMIN_ID)),
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, get_details, update_delivery
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_admin_order_details_hide_recipient_data_by_default(
    fake_admin_order_details: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    _, get_details, _ = fake_admin_order_details

    response = client.get(
        f"/internal/admin/orders/{ORDER_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["user_id"] == str(USER_ID)
    assert response.json()["delivery"]["recipient_name"] is None
    assert response.json()["delivery"]["recipient_phone"] is None
    assert response.json()["delivery"]["address"] is None
    assert "encrypted-Anna Customer" not in response.text
    get_details.assert_awaited_once_with(session=ANY, order_id=ORDER_ID)


def test_admin_order_details_decrypt_recipient_data_only_when_requested(
    fake_admin_order_details: tuple[FakeDbSession, AsyncMock, AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, get_details, _ = fake_admin_order_details
    encryption_key = Fernet.generate_key().decode()
    get_details.return_value = build_order_details(encryption_key=encryption_key)
    monkeypatch.setattr(
        admin_orders_api.settings,
        "delivery_pii_encryption_key",
        SecretStr(encryption_key),
    )

    response = client.get(
        f"/internal/admin/orders/{ORDER_ID}",
        params={"include_recipient_details": "true"},
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 200
    assert response.json()["delivery"]["recipient_name"] == "Anna Customer"
    assert response.json()["delivery"]["recipient_phone"] == "+49123456789"
    assert response.json()["delivery"]["address"] == "Main street 1"


def test_update_delivery_status_is_protected_and_commits(
    fake_admin_order_details: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    db_session, _, update_delivery = fake_admin_order_details

    response = client.patch(
        f"/internal/admin/orders/{ORDER_ID}/delivery",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={**admin_payload(), "status": "ready"},
    )

    assert response.status_code == 200
    assert response.json()["order_status"] == "paid"
    assert response.json()["delivery_status"] == "ready"
    assert update_delivery.await_args.kwargs["session"] is db_session
    assert update_delivery.await_args.kwargs["order_id"] == ORDER_ID
    assert update_delivery.await_args.kwargs["delivery_status"] is DeliveryStatus.READY
    assert update_delivery.await_args.kwargs["updated_by_user_id"] == ADMIN_ID
    db_session.enqueue_customer_notification.assert_awaited_once_with(
        session=db_session,
        order=update_delivery.return_value.order,
        event_type=NotificationEventType.DELIVERY_READY,
    )
    db_session.commit.assert_awaited_once_with()
