import json
from datetime import UTC
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.api import payment_webhooks as payment_webhooks_api
from app.core.config import settings
from app.db.models.notification import NotificationEventType
from app.db.session import get_db_session
from app.main import app
from app.security.mock_payment_webhook import (
    MOCK_PAYMENT_SIGNATURE_HEADER,
    build_mock_payment_signature,
)
from app.services.payments import (
    PaymentWebhookOrderUnavailableError,
    PaymentWebhookResult,
)

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_raw_payload() -> bytes:
    return json.dumps(
        {
            "provider_payment_id": "mock-payment-1",
            "status": "succeeded",
            "amount": 262300,
            "currency": "EUR",
        },
        separators=(",", ":"),
    ).encode()


def build_signature(payload: bytes) -> str:
    return build_mock_payment_signature(
        payload=payload,
        secret=settings.mock_payment_webhook_secret.get_secret_value(),
    )


@pytest.fixture
def fake_payment_webhooks_api(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    db_session = FakeDbSession()
    mark_succeeded = AsyncMock(
        return_value=PaymentWebhookResult(
            payment=SimpleNamespace(),
            order=SimpleNamespace(),
            is_duplicate=False,
        ),
    )
    enqueue_customer_notification = AsyncMock()
    db_session.enqueue_customer_notification = enqueue_customer_notification

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        payment_webhooks_api,
        "mark_payment_succeeded",
        mark_succeeded,
    )
    monkeypatch.setattr(
        payment_webhooks_api,
        "enqueue_customer_order_notification",
        enqueue_customer_notification,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, mark_succeeded
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def post_webhook(payload: bytes, signature: str | None) -> object:
    headers = {"Content-Type": "application/json"}
    if signature is not None:
        headers[MOCK_PAYMENT_SIGNATURE_HEADER] = signature

    return client.post("/webhooks/payments/mock", content=payload, headers=headers)


def test_mock_payment_webhook_rejects_missing_or_invalid_signature() -> None:
    payload = build_raw_payload()

    missing_signature_response = post_webhook(payload, signature=None)
    invalid_signature_response = post_webhook(payload, signature="invalid")

    assert missing_signature_response.status_code == 403
    assert invalid_signature_response.status_code == 403
    assert missing_signature_response.json() == {
        "detail": "Invalid payment webhook signature",
    }


def test_mock_payment_webhook_confirms_payment(
    fake_payment_webhooks_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, mark_succeeded = fake_payment_webhooks_api
    payload = build_raw_payload()

    response = post_webhook(payload, signature=build_signature(payload))

    assert response.status_code == 200
    assert response.json() == {"ok": True, "is_duplicate": False}
    mark_succeeded.assert_awaited_once_with(
        session=db_session,
        provider="mock",
        provider_payment_id="mock-payment-1",
        amount=262300,
        currency="EUR",
        now=ANY,
    )
    db_session.enqueue_customer_notification.assert_awaited_once_with(
        session=db_session,
        order=mark_succeeded.return_value.order,
        event_type=NotificationEventType.ORDER_PAID,
    )
    assert mark_succeeded.await_args.kwargs["now"].tzinfo is UTC
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_mock_payment_webhook_accepts_duplicate_delivery(
    fake_payment_webhooks_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, mark_succeeded = fake_payment_webhooks_api
    mark_succeeded.return_value = PaymentWebhookResult(
        payment=SimpleNamespace(),
        order=SimpleNamespace(),
        is_duplicate=True,
    )
    payload = build_raw_payload()

    response = post_webhook(payload, signature=build_signature(payload))

    assert response.status_code == 200
    assert response.json() == {"ok": True, "is_duplicate": True}
    db_session = fake_payment_webhooks_api[0]
    db_session.enqueue_customer_notification.assert_not_awaited()


def test_mock_payment_webhook_rejects_invalid_payload_after_signature(
    fake_payment_webhooks_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, mark_succeeded = fake_payment_webhooks_api
    payload = b'{"status":"succeeded"}'

    response = post_webhook(payload, signature=build_signature(payload))

    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid payment webhook payload"}
    mark_succeeded.assert_not_awaited()


def test_mock_payment_webhook_rejects_unavailable_order(
    fake_payment_webhooks_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, mark_succeeded = fake_payment_webhooks_api
    mark_succeeded.side_effect = PaymentWebhookOrderUnavailableError()
    payload = build_raw_payload()

    response = post_webhook(payload, signature=build_signature(payload))

    assert response.status_code == 409
    assert response.json() == {"detail": "Payment confirmation is invalid"}
    db_session.rollback.assert_awaited_once_with()
