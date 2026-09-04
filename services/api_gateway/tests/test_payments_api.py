from datetime import UTC, datetime, timedelta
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
from app.payment_providers.base import (
    PaymentProviderCreationUncertainError,
    PaymentProviderError,
    ProviderPaymentCreateResult,
)
from app.payment_providers.registry import PaymentProviderNotConfiguredError
from app.services.payments import (
    CompletePaymentCreationResult,
    OrderPaymentUnavailableError,
    PreparePaymentResult,
)

client = TestClient(app)

USER_ID = UUID("00000000-0000-0000-0000-000000000010")
ORDER_ID = UUID("00000000-0000-0000-0000-000000000040")
PAYMENT_ID = UUID("00000000-0000-0000-0000-000000000080")
IDEMPOTENCY_KEY = UUID("00000000-0000-0000-0000-000000000070")
RESERVATION_EXPIRES_AT = datetime.now(UTC) + timedelta(minutes=15)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_payment() -> SimpleNamespace:
    return SimpleNamespace(
        id=PAYMENT_ID,
        order_id=ORDER_ID,
        status=PaymentStatus.PENDING,
        provider="mock",
        amount=262300,
        currency="EUR",
        payment_url="https://payments.example.test/mock/payment-1",
    )


def build_prepare_payment_result(
    *,
    requires_provider_creation: bool = True,
    is_reused_payment: bool = False,
) -> PreparePaymentResult:
    return PreparePaymentResult(
        payment=build_payment(),
        reservation_expires_at=RESERVATION_EXPIRES_AT,
        requires_provider_creation=requires_provider_creation,
        is_reused_payment=is_reused_payment,
    )


def build_complete_payment_result(
    *,
    order_is_available: bool = True,
) -> CompletePaymentCreationResult:
    return CompletePaymentCreationResult(
        payment=build_payment(),
        order_is_available=order_is_available,
    )


@pytest.fixture
def fake_payments_api(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock, SimpleNamespace]:
    db_session = FakeDbSession()
    prepare = AsyncMock(return_value=build_prepare_payment_result())
    complete = AsyncMock(return_value=build_complete_payment_result())
    fail = AsyncMock()
    provider = SimpleNamespace(
        code="mock",
        create_payment=AsyncMock(
            return_value=ProviderPaymentCreateResult(
                provider_payment_id="mock-payment-1",
                payment_url="https://payments.example.test/mock/payment-1",
            ),
        ),
        recover_payment=AsyncMock(),
    )

    async def override_get_current_activated_user():
        return SimpleNamespace(id=USER_ID)

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(orders_api, "prepare_payment", prepare)
    monkeypatch.setattr(orders_api, "complete_payment_creation", complete)
    monkeypatch.setattr(orders_api, "fail_payment_creation", fail)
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
        yield db_session, prepare, complete, fail, provider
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


def test_create_payment_commits_before_calling_provider(
    fake_payments_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        SimpleNamespace,
    ],
) -> None:
    db_session, prepare, complete, _, provider = fake_payments_api

    async def create_after_preparation_commit(
        request: object,
    ) -> ProviderPaymentCreateResult:
        assert db_session.commit.await_count == 1
        return ProviderPaymentCreateResult(
            provider_payment_id="mock-payment-1",
            payment_url="https://payments.example.test/mock/payment-1",
        )

    provider.create_payment.side_effect = create_after_preparation_commit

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
    prepare.assert_awaited_once_with(
        session=db_session,
        user_id=USER_ID,
        order_id=ORDER_ID,
        idempotency_key=IDEMPOTENCY_KEY,
        provider_code="mock",
        now=ANY,
    )
    complete.assert_awaited_once_with(
        session=db_session,
        payment_id=PAYMENT_ID,
        provider_result=ProviderPaymentCreateResult(
            provider_payment_id="mock-payment-1",
            payment_url="https://payments.example.test/mock/payment-1",
        ),
        now=ANY,
    )
    assert db_session.commit.await_count == 2
    db_session.rollback.assert_not_awaited()


def test_create_payment_returns_existing_pending_payment(
    fake_payments_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        SimpleNamespace,
    ],
) -> None:
    db_session, prepare, complete, _, provider = fake_payments_api
    prepare.return_value = build_prepare_payment_result(
        requires_provider_creation=False,
        is_reused_payment=True,
    )

    response = client.post(
        f"/orders/{ORDER_ID}/payment",
        headers=payment_headers(),
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(PAYMENT_ID)
    provider.create_payment.assert_not_awaited()
    complete.assert_not_awaited()
    db_session.commit.assert_awaited_once_with()


def test_create_payment_rejects_unavailable_order(
    fake_payments_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        SimpleNamespace,
    ],
) -> None:
    db_session, prepare, _, _, _ = fake_payments_api
    prepare.side_effect = OrderPaymentUnavailableError()

    response = client.post(
        f"/orders/{ORDER_ID}/payment",
        headers=payment_headers(),
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Order is unavailable for payment"}
    db_session.rollback.assert_awaited_once_with()
    db_session.commit.assert_not_awaited()


def test_create_payment_marks_provider_failure(
    fake_payments_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        SimpleNamespace,
    ],
) -> None:
    db_session, _, complete, fail, provider = fake_payments_api
    provider.create_payment.side_effect = PaymentProviderError("Provider unavailable")

    response = client.post(
        f"/orders/{ORDER_ID}/payment",
        headers=payment_headers(),
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    fail.assert_awaited_once_with(
        session=db_session,
        payment_id=PAYMENT_ID,
        failure_code="provider_unavailable",
        now=ANY,
    )
    complete.assert_not_awaited()
    assert db_session.commit.await_count == 2


def test_create_payment_keeps_uncertain_creation_available_for_recovery(
    fake_payments_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        SimpleNamespace,
    ],
) -> None:
    db_session, _, complete, fail, provider = fake_payments_api
    provider.create_payment.side_effect = PaymentProviderCreationUncertainError()

    response = client.post(
        f"/orders/{ORDER_ID}/payment",
        headers=payment_headers(),
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Payment creation is still being processed"}
    fail.assert_not_awaited()
    complete.assert_not_awaited()
    assert db_session.commit.await_count == 1


def test_create_payment_recovers_reused_creating_payment(
    fake_payments_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        SimpleNamespace,
    ],
) -> None:
    db_session, prepare, complete, fail, provider = fake_payments_api
    prepare.return_value = build_prepare_payment_result(is_reused_payment=True)
    provider.recover_payment.return_value = ProviderPaymentCreateResult(
        provider_payment_id="crypto-pay-invoice-1",
        payment_url="https://t.me/CryptoTestnetBot?start=invoice",
    )

    response = client.post(
        f"/orders/{ORDER_ID}/payment",
        headers=payment_headers(),
    )

    assert response.status_code == 200
    provider.create_payment.assert_not_awaited()
    provider.recover_payment.assert_awaited_once()
    complete.assert_awaited_once()
    fail.assert_not_awaited()
    assert db_session.commit.await_count == 2


def test_create_payment_requires_an_idempotency_key(
    fake_payments_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        SimpleNamespace,
    ],
) -> None:
    _, prepare, _, _, _ = fake_payments_api

    response = client.post(f"/orders/{ORDER_ID}/payment")

    assert response.status_code == 422
    prepare.assert_not_awaited()


def test_create_payment_returns_503_for_provider_configuration_or_database_failure(
    fake_payments_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        SimpleNamespace,
    ],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_session, prepare, _, _, _ = fake_payments_api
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
    assert prepare.await_count == 0
    db_session.rollback.assert_awaited_once_with()

    prepare.side_effect = SQLAlchemyError("Database unavailable")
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
