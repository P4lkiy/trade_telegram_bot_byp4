from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_admin_bot_internal_auth
from app.db.session import get_db_session
from app.services.analytics import AnalyticsOverview, get_analytics_overview

router = APIRouter(
    prefix="/internal/admin/analytics",
    tags=["internal-admin-analytics"],
    dependencies=[Depends(require_admin_bot_internal_auth)],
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
