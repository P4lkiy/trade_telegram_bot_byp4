import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

from fastapi.testclient import TestClient

from app.api import admin_orders as admin_orders_api
from app.api.dependencies import require_admin_bot_internal_auth
from app.db.models.delivery import DeliveryStatus
from app.db.models.order import OrderPaymentMethod, OrderStatus
from app.db.session import get_db_session
from app.main import app
from app.services.admin_order_browser import OrderSummary, OrderSummaryPage
from app.services.admin_order_browser import browse_admin_orders

ORDER_ID = UUID("00000000-0000-0000-0000-000000000040")


def test_order_browse_requires_internal_auth() -> None:
    response = TestClient(app).get("/internal/admin/orders/browse?bucket=paid")
    assert response.status_code == 401


def test_order_browse_returns_only_summary_and_passes_filters(monkeypatch) -> None:
    browse = AsyncMock(
        return_value=OrderSummaryPage(
            items=(
                OrderSummary(
                    id=ORDER_ID,
                    status=OrderStatus.PAID,
                    delivery_status=DeliveryStatus.READY,
                    payment_method=OrderPaymentMethod.CASH,
                    total_amount=2500,
                    currency="EUR",
                    created_at=datetime(2030, 1, 1, tzinfo=UTC),
                ),
            ),
            has_more=False,
        )
    )
    monkeypatch.setattr(admin_orders_api, "browse_admin_orders", browse)
    fake_session = object()
    app.dependency_overrides[require_admin_bot_internal_auth] = lambda: None
    app.dependency_overrides[get_db_session] = lambda: fake_session
    try:
        response = TestClient(app).get(
            "/internal/admin/orders/browse",
            params={"bucket": "paid", "offset": 10, "limit": 10},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["items"][0]["id"] == str(ORDER_ID)
    assert "recipient_phone" not in response.text
    assert "address" not in response.text
    browse.assert_awaited_once_with(
        session=fake_session, bucket="paid", query=None, offset=10, limit=10
    )


def test_order_browse_rejects_unfiltered_request() -> None:
    app.dependency_overrides[require_admin_bot_internal_auth] = lambda: None
    app.dependency_overrides[get_db_session] = lambda: object()
    try:
        response = TestClient(app).get("/internal/admin/orders/browse")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 422


def test_order_browse_limits_page_and_filters_status() -> None:
    async def scenario() -> None:
        order = SimpleNamespace(
            id=ORDER_ID,
            status=OrderStatus.PAID,
            payment_method=OrderPaymentMethod.CASH,
            total_amount=2500,
            currency="EUR",
            created_at=datetime(2030, 1, 1, tzinfo=UTC),
        )
        session = SimpleNamespace(
            execute=AsyncMock(
                return_value=SimpleNamespace(
                    all=lambda: [(order, DeliveryStatus.READY)] * 11
                )
            )
        )

        page = await browse_admin_orders(session, bucket="ready", limit=10)

        assert len(page.items) == 10
        assert page.has_more is True
        sql = str(session.execute.await_args.args[0].compile())
        assert "deliveries.status" in sql
        assert "orders.status" in sql
        assert "LIMIT" in sql

    asyncio.run(scenario())
