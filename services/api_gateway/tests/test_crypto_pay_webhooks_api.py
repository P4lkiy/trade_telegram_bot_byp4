import json
from datetime import UTC
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import payment_webhooks as payment_webhooks_api
from app.core.config import settings
from app.db.models.notification import NotificationEventType
from app.db.session import get_db_session
from app.main import app
from app.security.crypto_pay_webhook import build_crypto_pay_webhook_signature
from app.services.payment_webhooks import RecordPaymentWebhookEventResult
from app.services.payments import PaymentWebhookResult
from app.services.payments import PaymentWebhookNotFoundError


CRYPTO_PAY_API_TOKEN = "test-crypto-pay-api-token"
CRYPTO_PAY_PATH_SECRET = "test-crypto-pay-path-secret-1234567890"
PAYMENT_ID = UUID("00000000-0000-0000-0000-000000000080")
ORDER_ID = UUID("00000000-0000-0000-0000-000000000040")
USER_ID = UUID("00000000-0000-0000-0000-000000000010")

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_raw_payload() -> bytes:
    return json.dumps(
        {
            "update_id": 1,
            "update_type": "invoice_paid",
            "request_date": "2030-01-01T12:00:00+00:00",
            "payload": {
                "invoice_id": 123456,
                "currency_type": "fiat",
                "fiat": "EUR",
                "amount": "2623.00",
                "status": "paid",
                "payload": str(PAYMENT_ID),
            },
        },
        separators=(",", ":"),
    ).encode()


@pytest.fixture
def fake_crypto_pay_webhooks_api(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock, AsyncMock]:
    db_session = FakeDbSession()
    mark_succeeded = AsyncMock(
        return_value=PaymentWebhookResult(
            payment=SimpleNamespace(id=PAYMENT_ID),
            order=SimpleNamespace(id=ORDER_ID, user_id=USER_ID),
            is_duplicate=False,
        ),
    )
    enqueue_customer_notification = AsyncMock()
    record_event = AsyncMock(
        return_value=RecordPaymentWebhookEventResult(
            event=SimpleNamespace(id=UUID("00000000-0000-0000-0000-000000000090")),
            is_duplicate=False,
        ),
    )
    mark_processed = AsyncMock()
    mark_for_manual_review = AsyncMock()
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
    monkeypatch.setattr(
        payment_webhooks_api,
        "record_payment_webhook_event",
        record_event,
    )
    monkeypatch.setattr(
        payment_webhooks_api,
        "mark_payment_webhook_event_processed",
        mark_processed,
    )
    monkeypatch.setattr(
        payment_webhooks_api,
        "mark_payment_webhook_event_for_manual_review",
        mark_for_manual_review,
    )
    monkeypatch.setattr(
        settings,
        "crypto_pay_api_token",
        SecretStr(CRYPTO_PAY_API_TOKEN),
    )
    monkeypatch.setattr(
        settings,
        "crypto_pay_webhook_path_secret",
        SecretStr(CRYPTO_PAY_PATH_SECRET),
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield (
            db_session,
            mark_succeeded,
            record_event,
            mark_processed,
            mark_for_manual_review,
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def post_webhook(
    path_secret: str,
    signature: str,
    raw_payload: bytes | None = None,
) -> object:
    raw_payload = raw_payload or build_raw_payload()
    return client.post(
        f"/webhooks/payments/crypto-pay/{path_secret}",
        content=raw_payload,
        headers={
            "Content-Type": "application/json",
            "crypto-pay-api-signature": signature,
        },
    )


def test_crypto_pay_webhook_confirms_matching_payment(
    fake_crypto_pay_webhooks_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, mark_succeeded, record_event, mark_processed, _ = (
        fake_crypto_pay_webhooks_api
    )
    signature = build_crypto_pay_webhook_signature(
        payload=build_raw_payload(),
        api_token=CRYPTO_PAY_API_TOKEN,
    )

    response = post_webhook(CRYPTO_PAY_PATH_SECRET, signature)

    assert response.status_code == 200
    assert response.json() == {"ok": True, "is_duplicate": False}
    mark_succeeded.assert_awaited_once_with(
        session=db_session,
        provider="crypto_pay",
        provider_payment_id="123456",
        amount=262300,
        currency="EUR",
        expected_payment_id=PAYMENT_ID,
        provider_paid_at=None,
        now=ANY,
    )
    assert mark_succeeded.await_args.kwargs["now"].tzinfo is UTC
    db_session.enqueue_customer_notification.assert_awaited_once_with(
        session=db_session,
        order=mark_succeeded.return_value.order,
        event_type=NotificationEventType.ORDER_PAID,
    )
    record_event.assert_awaited_once_with(
        session=db_session,
        provider="crypto_pay",
        provider_payment_id="123456",
        event_type="invoice_paid",
        expected_payment_id=PAYMENT_ID,
        amount=262300,
        currency="EUR",
        provider_paid_at=None,
    )
    mark_processed.assert_awaited_once()
    db_session.commit.assert_awaited_once_with()


def test_crypto_pay_webhook_rejects_invalid_path_or_signature(
    fake_crypto_pay_webhooks_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    _, mark_succeeded, _, _, _ = fake_crypto_pay_webhooks_api
    valid_signature = build_crypto_pay_webhook_signature(
        payload=build_raw_payload(),
        api_token=CRYPTO_PAY_API_TOKEN,
    )

    invalid_path_response = post_webhook("wrong-path-secret", valid_signature)
    invalid_signature_response = post_webhook(CRYPTO_PAY_PATH_SECRET, "invalid")

    assert invalid_path_response.status_code == 404
    assert invalid_signature_response.status_code == 403
    mark_succeeded.assert_not_awaited()


def test_crypto_pay_webhook_does_not_duplicate_customer_notification(
    fake_crypto_pay_webhooks_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, mark_succeeded, _, mark_processed, _ = fake_crypto_pay_webhooks_api
    mark_succeeded.return_value = PaymentWebhookResult(
        payment=SimpleNamespace(id=PAYMENT_ID),
        order=SimpleNamespace(id=ORDER_ID, user_id=USER_ID),
        is_duplicate=True,
    )
    signature = build_crypto_pay_webhook_signature(
        payload=build_raw_payload(),
        api_token=CRYPTO_PAY_API_TOKEN,
    )

    response = post_webhook(CRYPTO_PAY_PATH_SECRET, signature)

    assert response.status_code == 200
    assert response.json() == {"ok": True, "is_duplicate": True}
    db_session.enqueue_customer_notification.assert_not_awaited()
    mark_processed.assert_awaited_once()
    db_session.commit.assert_awaited_once_with()


def test_crypto_pay_webhook_acknowledges_duplicate_delivery(
    fake_crypto_pay_webhooks_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, mark_succeeded, record_event, mark_processed, _ = (
        fake_crypto_pay_webhooks_api
    )
    record_event.return_value = RecordPaymentWebhookEventResult(
        event=SimpleNamespace(),
        is_duplicate=True,
    )
    signature = build_crypto_pay_webhook_signature(
        payload=build_raw_payload(),
        api_token=CRYPTO_PAY_API_TOKEN,
    )

    response = post_webhook(CRYPTO_PAY_PATH_SECRET, signature)

    assert response.status_code == 200
    assert response.json() == {"ok": True, "is_duplicate": True}
    mark_succeeded.assert_not_awaited()
    mark_processed.assert_not_awaited()
    db_session.enqueue_customer_notification.assert_not_awaited()
    db_session.commit.assert_awaited_once_with()


def test_crypto_pay_webhook_records_unknown_payment_for_manual_review(
    fake_crypto_pay_webhooks_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, mark_succeeded, _, mark_processed, mark_for_manual_review = (
        fake_crypto_pay_webhooks_api
    )
    mark_succeeded.side_effect = PaymentWebhookNotFoundError()
    signature = build_crypto_pay_webhook_signature(
        payload=build_raw_payload(),
        api_token=CRYPTO_PAY_API_TOKEN,
    )

    response = post_webhook(CRYPTO_PAY_PATH_SECRET, signature)

    assert response.status_code == 200
    assert response.json() == {"ok": True, "is_duplicate": False}
    mark_processed.assert_not_awaited()
    mark_for_manual_review.assert_awaited_once()
    db_session.commit.assert_awaited_once_with()


def test_crypto_pay_webhook_rejects_unsupported_fiat_currency(
    fake_crypto_pay_webhooks_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    _, mark_succeeded, _, _, _ = fake_crypto_pay_webhooks_api
    raw_payload = build_raw_payload().replace(b'"EUR"', b'"JPY"')
    signature = build_crypto_pay_webhook_signature(
        payload=raw_payload,
        api_token=CRYPTO_PAY_API_TOKEN,
    )

    response = post_webhook(
        CRYPTO_PAY_PATH_SECRET,
        signature,
        raw_payload=raw_payload,
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Invalid payment webhook payload"}
    mark_succeeded.assert_not_awaited()
