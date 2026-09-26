from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import admin_analytics as admin_analytics_api
from app.api import dependencies
from app.db.session import get_db_session
from app.main import app
from app.services.analytics import (
    AnalyticsLowStockVariant,
    AnalyticsMoneySummary,
    AnalyticsOverview,
    AnalyticsTopVariant,
)

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"
PERIOD_START = datetime(2030, 1, 1, tzinfo=UTC)
PERIOD_END = datetime(2030, 2, 1, tzinfo=UTC)

client = TestClient(app)


class FakeDbSession:
    async def rollback(self) -> None:
        pass


@pytest.fixture
def fake_analytics_query(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    get_overview = AsyncMock(
        return_value=AnalyticsOverview(
            period_start=PERIOD_START,
            period_end=PERIOD_END,
            orders_created_count=8,
            orders_canceled_count=1,
            pending_review_count=2,
            awaiting_payment_count=3,
            money=(
                AnalyticsMoneySummary(
                    currency="EUR",
                    paid_amount=12000,
                    items_revenue_amount=10000,
                    items_cost_amount=6500,
                    items_profit_amount=3500,
                    paid_orders_count=4,
                ),
            ),
            top_variants=(
                AnalyticsTopVariant(
                    sku="BOOK-001",
                    product_title="Book",
                    variant_title="Hardcover",
                    quantity=4,
                    revenue_amount=10000,
                    cost_amount=6500,
                    currency="EUR",
                ),
            ),
            low_stock_variants=(
                AnalyticsLowStockVariant(
                    sku="BOOK-001",
                    product_title="Book",
                    variant_title="Hardcover",
                    stock_quantity=2,
                    reserved_quantity=1,
                    available_quantity=1,
                ),
            ),
        )
    )

    async def override_get_db_session():
        yield FakeDbSession()

    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )
    monkeypatch.setattr(admin_analytics_api, "get_analytics_overview", get_overview)
    app.dependency_overrides[get_db_session] = override_get_db_session
    try:
        yield get_overview
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_analytics_requires_internal_secret() -> None:
    response = client.get(
        "/internal/admin/analytics/overview",
        params={
            "period_start": PERIOD_START.isoformat(),
            "period_end": PERIOD_END.isoformat(),
        },
    )

    assert response.status_code == 401


def test_analytics_returns_aggregated_data(
    fake_analytics_query: AsyncMock,
) -> None:
    response = client.get(
        "/internal/admin/analytics/overview",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        params={
            "period_start": PERIOD_START.isoformat(),
            "period_end": PERIOD_END.isoformat(),
        },
    )

    assert response.status_code == 200
    assert response.json()["money"][0]["items_profit_amount"] == 3500
    assert response.json()["top_variants"][0]["sku"] == "BOOK-001"
    assert response.json()["low_stock_variants"][0]["available_quantity"] == 1
    assert fake_analytics_query.await_args.kwargs["period_start"] == PERIOD_START
    assert fake_analytics_query.await_args.kwargs["period_end"] == PERIOD_END


def test_analytics_rejects_invalid_period(
    fake_analytics_query: AsyncMock,
) -> None:
    response = client.get(
        "/internal/admin/analytics/overview",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        params={
            "period_start": PERIOD_END.isoformat(),
            "period_end": PERIOD_START.isoformat(),
        },
    )

    assert response.status_code == 422
    fake_analytics_query.assert_not_awaited()
