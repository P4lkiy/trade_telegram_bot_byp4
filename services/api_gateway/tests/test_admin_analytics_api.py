from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import UUID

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
    AuditReportTooLargeError,
    PaidOrderAuditRow,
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


def test_monthly_audit_exports_paid_orders_in_berlin_calendar_month(
    fake_analytics_query: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    query = AsyncMock(
        return_value=(
            PaidOrderAuditRow(
                order_id=UUID("00000000-0000-0000-0000-000000000040"),
                created_at=datetime(2030, 3, 1, 8, tzinfo=UTC),
                paid_at=datetime(2030, 3, 2, 9, tzinfo=UTC),
                order_status="paid",
                payment_method="cash",
                currency="EUR",
                order_total_amount=2500,
                paid_amount=2500,
                delivery_amount=500,
                items_revenue_amount=2000,
                items_cost_amount=1200,
            ),
        )
    )
    monkeypatch.setattr(admin_analytics_api, "get_paid_order_audit_rows", query)

    response = client.get(
        "/internal/admin/analytics/monthly-audit.csv",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        params={"year": 2030, "month": 3},
    )

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert "monthly-audit-2030-03.csv" in response.headers["Content-Disposition"]
    assert response.content.startswith(b"\xef\xbb\xbf")
    assert b"2500,2500,500,2000,1200,800" in response.content
    assert query.await_args.kwargs["period_start"] == datetime(
        2030, 2, 28, 23, tzinfo=UTC
    )
    assert query.await_args.kwargs["period_end"] == datetime(
        2030, 3, 31, 22, tzinfo=UTC
    )


def test_monthly_audit_rejects_large_report(
    fake_analytics_query: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    query = AsyncMock(side_effect=AuditReportTooLargeError("Too many paid orders"))
    monkeypatch.setattr(admin_analytics_api, "get_paid_order_audit_rows", query)

    response = client.get(
        "/internal/admin/analytics/monthly-audit.csv",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        params={"year": 2030, "month": 3},
    )

    assert response.status_code == 413
