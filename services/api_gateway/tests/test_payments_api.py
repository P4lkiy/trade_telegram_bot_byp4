from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api import orders as orders_api
from app.api.dependencies import get_current_activated_user
from app.db.models.payment import PaymentStatus
from app.db.session import get_db_session
from app.main import app
from app.payment_providers.registry import PaymentProviderNotConfiguredError
from app.services.payments import CreatePaymentResult, OrderPaymentUnavailableError

client = TestClient(app)

USER_ID = UUID("00000000-0000-0000-0000-000000000010")
ORDER_ID = UUID("00000000-0000-0000-0000-000000000040")
PAYMENT_ID = UUID("00000000-0000-0000-0000-000000000080")
IDEMPOTENCY_KEY = UUID("00000000-0000-0000-0000-000000000070")


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_create_payment_result(
    is_reused_payment: bool = False,
) -> CreatePaymentResult:
    return CreatePaymentResult(
        payment=SimpleNamespace(
            id=PAYMENT_ID,
            status=PaymentStatus.PENDING,
            provider="mock",
            amount=262300,
            currency="EUR",
            payment_url="https://payments.example.test/mock/payment-1",
        ),
        is_reused_payment=is_reused_payment,
    )


@pytest.fixture
def fake_payments_api(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, object]:
    db_session = FakeDbSession()
    create = AsyncMock(return_value=build_create_payment_result())
    provider = SimpleNamespace(code="mock")

    async def override_get_current_activated_user():
        return SimpleNamespace(id=USER_ID)

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(orders_api, "create_payment", create)
    monkeypatch.setattr(
        orders_api,
        "get_payment_provider",
        lambda _: provider,
    )
    app.dependency_overrides[get_current_activated_user] = (
        override_get_current_activated_user
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, create, provider
    finally:
        app.dependency_overrides.pop(get_current_activated_user, None)
        app.dependency_overrides.pop(get_db_session, None)


def payment_headers() -> dict[str, str]:
    return {"Idempotency-Key": str(IDEMPOTENCY_KEY)}


def test_create_payment_requires_miniapp_session() -> None:
    response = client.post(
        f"/orders/{ORDER_ID}/payment",
        headers=payment_headers(),
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_create_payment_returns_payment_url(
    fake_payments_api: tuple[FakeDbSession, AsyncMock, object],
) -> None:
    db_session, create, provider = fake_payments_api

    response = client.post(
        f"/orders/{ORDER_ID}/payment",
        headers=payment_headers(),
    )

    assert response.status_code == 201
    assert response.json() == {
        "id": str(PAYMENT_ID),
        "status": "pending",
        "provider": "mock",
        "amount": 262300,
        "currency": "EUR",
        "payment_url": "https://payments.example.test/mock/payment-1",
    }
    create.assert_awaited_once_with(
        session=db_session,
        user_id=USER_ID,
        order_id=ORDER_ID,
        idempotency_key=IDEMPOTENCY_KEY,
        provider=provider,
        now=ANY,
    )
    assert create.await_args.kwargs["now"].tzinfo is not None
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_create_payment_returns_existing_payment(
    fake_payments_api: tuple[FakeDbSession, AsyncMock, object],
) -> None:
    db_session, create, _ = fake_payments_api
    create.return_value = build_create_payment_result(is_reused_payment=True)

    response = client.post(
        f"/orders/{ORDER_ID}/payment",
        headers=payment_headers(),
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(PAYMENT_ID)
    db_session.commit.assert_awaited_once_with()


def test_create_payment_rejects_unavailable_order(
    fake_payments_api: tuple[FakeDbSession, AsyncMock, object],
) -> None:
    db_session, create, _ = fake_payments_api
    create.side_effect = OrderPaymentUnavailableError()

    response = client.post(
        f"/orders/{ORDER_ID}/payment",
        headers=payment_headers(),
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Order is unavailable for payment"}
    db_session.rollback.assert_awaited_once_with()
    db_session.commit.assert_not_awaited()


def test_create_payment_requires_an_idempotency_key(
    fake_payments_api: tuple[FakeDbSession, AsyncMock, object],
) -> None:
    _, create, _ = fake_payments_api

    response = client.post(f"/orders/{ORDER_ID}/payment")

    assert response.status_code == 422
    create.assert_not_awaited()


def test_create_payment_returns_503_for_provider_or_database_failure(
    fake_payments_api: tuple[FakeDbSession, AsyncMock, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_session, create, _ = fake_payments_api
    monkeypatch.setattr(
        orders_api,
        "get_payment_provider",
        lambda _: (_ for _ in ()).throw(PaymentProviderNotConfiguredError()),
    )

    response = client.post(
        f"/orders/{ORDER_ID}/payment",
        headers=payment_headers(),
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    assert create.await_count == 0
    db_session.rollback.assert_awaited_once_with()

    create.side_effect = SQLAlchemyError("Database unavailable")
    monkeypatch.setattr(
        orders_api,
        "get_payment_provider",
        lambda _: SimpleNamespace(code="mock"),
    )
    db_session.rollback.reset_mock()

    response = client.post(
        f"/orders/{ORDER_ID}/payment",
        headers=payment_headers(),
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    db_session.rollback.assert_awaited_once_with()
