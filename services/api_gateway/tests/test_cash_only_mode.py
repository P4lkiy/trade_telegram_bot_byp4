from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_activated_user
from app.api import orders as orders_api
from app.core.config import settings
from app.db.session import get_db_session
from app.main import app
from app.services.orders import CheckoutCartEmptyError


@pytest.fixture
def cash_only_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "cash_only_enabled", True)
    session = AsyncMock()

    async def override_db_session():
        yield session

    app.dependency_overrides[get_current_activated_user] = lambda: SimpleNamespace(
        id=uuid4()
    )
    app.dependency_overrides[get_db_session] = override_db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_current_activated_user, None)
        app.dependency_overrides.pop(get_db_session, None)


def checkout_payload(payment_method: str) -> dict[str, object]:
    return {
        "delivery_method_id": str(uuid4()),
        "delivery": {"pickup_point_code": "store"},
        "payment_method": payment_method,
    }


def test_cash_only_checkout_rejects_crypto_before_creating_order(
    cash_only_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout = AsyncMock()
    monkeypatch.setattr(orders_api, "checkout_cart", checkout)

    response = cash_only_client.post(
        "/orders/checkout",
        headers={"Idempotency-Key": str(uuid4())},
        json=checkout_payload("crypto"),
    )

    assert response.status_code == 422
    checkout.assert_not_awaited()


def test_cash_only_checkout_still_allows_cash(
    cash_only_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout = AsyncMock(side_effect=CheckoutCartEmptyError())
    monkeypatch.setattr(orders_api, "checkout_cart", checkout)

    response = cash_only_client.post(
        "/orders/checkout",
        headers={"Idempotency-Key": str(uuid4())},
        json=checkout_payload("cash"),
    )

    assert response.status_code == 409
    checkout.assert_awaited_once()


def test_cash_only_mode_disables_payment_creation_and_webhooks(
    cash_only_client: TestClient,
) -> None:
    order_id = uuid4()
    payment = cash_only_client.post(
        f"/orders/{order_id}/payment",
        headers={"Idempotency-Key": str(uuid4())},
    )
    mock_webhook = cash_only_client.post("/webhooks/payments/mock", json={})
    crypto_webhook = cash_only_client.post(
        "/webhooks/payments/crypto-pay/invalid", json={}
    )

    assert payment.status_code == 404
    assert mock_webhook.status_code == 404
    assert crypto_webhook.status_code == 404
