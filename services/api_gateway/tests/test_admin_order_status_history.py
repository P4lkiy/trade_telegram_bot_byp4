from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from app.api import admin_orders as admin_orders_api
from app.api import dependencies
from app.db.models.delivery import DeliveryStatus
from app.db.models.order import OrderStatus
from app.db.session import get_db_session
from app.main import app
from app.services.status_events import OrderStatusHistory

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"
ORDER_ID = UUID("00000000-0000-0000-0000-000000000040")
ADMIN_ID = UUID("00000000-0000-0000-0000-000000000001")
NOW = datetime(2030, 1, 1, 12, 0, tzinfo=UTC)

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.rollback = AsyncMock()


@pytest.fixture
def fake_status_history(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    db_session = FakeDbSession()
    get_history = AsyncMock(
        return_value=OrderStatusHistory(
            order_events=(
                SimpleNamespace(
                    previous_status=OrderStatus.PENDING_REVIEW,
                    new_status=OrderStatus.AWAITING_PAYMENT,
                    actor_user_id=ADMIN_ID,
                    source="admin",
                    reason_code="order_accepted",
                    created_at=NOW,
                ),
            ),
            delivery_events=(
                SimpleNamespace(
                    previous_status=DeliveryStatus.PENDING,
                    new_status=DeliveryStatus.READY,
                    actor_user_id=ADMIN_ID,
                    source="admin",
                    reason_code="delivery_ready",
                    tracking_number=None,
                    created_at=NOW,
                ),
            ),
        ),
    )

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )
    monkeypatch.setattr(
        admin_orders_api,
        "get_order_status_history",
        get_history,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, get_history
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_status_history_requires_internal_admin_secret(
    fake_status_history: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, get_history = fake_status_history

    response = client.get(f"/internal/admin/orders/{ORDER_ID}/status-history")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}
    get_history.assert_not_awaited()


def test_status_history_returns_order_and_delivery_events(
    fake_status_history: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, get_history = fake_status_history

    response = client.get(
        f"/internal/admin/orders/{ORDER_ID}/status-history",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == {
        "order_id": str(ORDER_ID),
        "order_events": [
            {
                "previous_status": "pending_review",
                "new_status": "awaiting_payment",
                "actor_user_id": str(ADMIN_ID),
                "source": "admin",
                "reason_code": "order_accepted",
                "created_at": "2030-01-01T12:00:00Z",
            },
        ],
        "delivery_events": [
            {
                "previous_status": "pending",
                "new_status": "ready",
                "actor_user_id": str(ADMIN_ID),
                "source": "admin",
                "reason_code": "delivery_ready",
                "tracking_number": None,
                "created_at": "2030-01-01T12:00:00Z",
            },
        ],
    }
    get_history.assert_awaited_once_with(session=ANY, order_id=ORDER_ID)


def test_status_history_returns_404_for_missing_order(
    fake_status_history: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, get_history = fake_status_history
    get_history.return_value = None

    response = client.get(
        f"/internal/admin/orders/{ORDER_ID}/status-history",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Order not found"}


def test_status_history_rolls_back_database_failure(
    fake_status_history: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, get_history = fake_status_history
    get_history.side_effect = SQLAlchemyError("Database unavailable")

    response = client.get(
        f"/internal/admin/orders/{ORDER_ID}/status-history",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    db_session.rollback.assert_awaited_once_with()
