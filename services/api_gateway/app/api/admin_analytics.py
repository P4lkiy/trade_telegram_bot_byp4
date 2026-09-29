import csv
from datetime import UTC, datetime
from io import StringIO
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_admin_bot_internal_auth
from app.db.session import get_db_session
from app.services.analytics import (
    AnalyticsOverview,
    AuditReportTooLargeError,
    PaidOrderAuditRow,
    get_analytics_overview,
    get_paid_order_audit_rows,
)

router = APIRouter(
    prefix="/internal/admin/analytics",
    tags=["internal-admin-analytics"],
    dependencies=[Depends(require_admin_bot_internal_auth)],
)
REPORT_TIMEZONE = ZoneInfo("Europe/Berlin")


def build_monthly_audit_csv(rows: tuple[PaidOrderAuditRow, ...]) -> bytes:
    output = StringIO()
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(
        (
            "order_id",
            "created_at_utc",
            "paid_at_utc",
            "order_status",
            "payment_method",
            "currency",
            "order_total_minor",
            "paid_amount_minor",
            "delivery_amount_minor",
            "items_revenue_minor",
            "items_cost_minor",
            "items_profit_minor",
        )
    )
    for row in rows:
        writer.writerow(
            (
                str(row.order_id),
                row.created_at.isoformat(),
                row.paid_at.isoformat(),
                row.order_status,
                row.payment_method,
                row.currency,
                row.order_total_amount,
                row.paid_amount,
                row.delivery_amount,
                row.items_revenue_amount,
                row.items_cost_amount,
                row.items_revenue_amount - row.items_cost_amount,
            )
        )
    return ("\ufeff" + output.getvalue()).encode("utf-8")


@router.get("/monthly-audit.csv")
async def download_monthly_audit(
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    year: Annotated[int, Query(ge=2000, le=2100)],
    month: Annotated[int, Query(ge=1, le=12)],
) -> Response:
    start = datetime(year, month, 1, tzinfo=REPORT_TIMEZONE)
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    end = datetime(next_year, next_month, 1, tzinfo=REPORT_TIMEZONE)
    try:
        rows = await get_paid_order_audit_rows(
            db_session,
            period_start=start.astimezone(UTC),
            period_end=end.astimezone(UTC),
        )
    except AuditReportTooLargeError as error:
        raise HTTPException(status_code=413, detail=str(error)) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=503, detail="Service temporarily unavailable"
        ) from error
    return Response(
        content=build_monthly_audit_csv(rows),
        media_type="text/csv; charset=utf-8",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="monthly-audit-{year:04d}-{month:02d}.csv"',
        },
    )


class AnalyticsMoneyResponse(BaseModel):
    currency: str
    paid_amount: int
    items_revenue_amount: int
    items_cost_amount: int
    items_profit_amount: int
    paid_orders_count: int


class AnalyticsTopVariantResponse(BaseModel):
    sku: str
    product_title: str
    variant_title: str
    quantity: int
    revenue_amount: int
    cost_amount: int
    currency: str


class AnalyticsLowStockVariantResponse(BaseModel):
    sku: str
    product_title: str
    variant_title: str
    stock_quantity: int
    reserved_quantity: int
    available_quantity: int


class AnalyticsOverviewResponse(BaseModel):
    period_start: datetime
    period_end: datetime
    orders_created_count: int
    orders_canceled_count: int
    pending_review_count: int
    awaiting_payment_count: int
    money: list[AnalyticsMoneyResponse]
    top_variants: list[AnalyticsTopVariantResponse]
    low_stock_variants: list[AnalyticsLowStockVariantResponse]


def build_analytics_response(overview: AnalyticsOverview) -> AnalyticsOverviewResponse:
    return AnalyticsOverviewResponse(
        period_start=overview.period_start,
        period_end=overview.period_end,
        orders_created_count=overview.orders_created_count,
        orders_canceled_count=overview.orders_canceled_count,
        pending_review_count=overview.pending_review_count,
        awaiting_payment_count=overview.awaiting_payment_count,
        money=[AnalyticsMoneyResponse(**item.__dict__) for item in overview.money],
        top_variants=[
            AnalyticsTopVariantResponse(**item.__dict__)
            for item in overview.top_variants
        ],
        low_stock_variants=[
            AnalyticsLowStockVariantResponse(**item.__dict__)
            for item in overview.low_stock_variants
        ],
    )


@router.get("/overview", response_model=AnalyticsOverviewResponse)
async def read_analytics_overview(
    period_start: Annotated[datetime, Query()],
    period_end: Annotated[datetime, Query()],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    top_variants_limit: Annotated[int, Query(ge=1, le=20)] = 5,
    low_stock_limit: Annotated[int, Query(ge=1, le=20)] = 5,
) -> AnalyticsOverviewResponse:
    if period_start >= period_end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="period_start must be before period_end",
        )

    try:
        overview = await get_analytics_overview(
            session=db_session,
            period_start=period_start,
            period_end=period_end,
            top_variants_limit=top_variants_limit,
            low_stock_limit=low_stock_limit,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error),
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return build_analytics_response(overview)
