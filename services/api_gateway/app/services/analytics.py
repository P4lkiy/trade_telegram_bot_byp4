from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.order import Order, OrderItem, OrderStatus
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.product import Product, ProductVariant


@dataclass(frozen=True)
class AnalyticsMoneySummary:
    currency: str
    paid_amount: int
    items_revenue_amount: int
    items_cost_amount: int
    items_profit_amount: int
    paid_orders_count: int


@dataclass(frozen=True)
class AnalyticsTopVariant:
    sku: str
    product_title: str
    variant_title: str
    quantity: int
    revenue_amount: int
    cost_amount: int
    currency: str


@dataclass(frozen=True)
class AnalyticsLowStockVariant:
    sku: str
    product_title: str
    variant_title: str
    stock_quantity: int
    reserved_quantity: int
    available_quantity: int


@dataclass(frozen=True)
class AnalyticsOverview:
    period_start: datetime
    period_end: datetime
    orders_created_count: int
    orders_canceled_count: int
    pending_review_count: int
    awaiting_payment_count: int
    money: tuple[AnalyticsMoneySummary, ...]
    top_variants: tuple[AnalyticsTopVariant, ...]
    low_stock_variants: tuple[AnalyticsLowStockVariant, ...]


@dataclass(frozen=True)
class PaidOrderAuditRow:
    order_id: UUID
    created_at: datetime
    paid_at: datetime
    order_status: str
    payment_method: str
    currency: str
    order_total_amount: int
    paid_amount: int
    delivery_amount: int
    items_revenue_amount: int
    items_cost_amount: int


class AuditReportTooLargeError(ValueError):
    pass


async def get_paid_order_audit_rows(
    session: AsyncSession,
    *,
    period_start: datetime,
    period_end: datetime,
    max_orders: int = 10_000,
) -> tuple[PaidOrderAuditRow, ...]:
    if (
        period_start.tzinfo is None
        or period_end.tzinfo is None
        or period_start >= period_end
    ):
        raise ValueError("Invalid audit period")

    paid = (
        select(
            Payment.order_id.label("order_id"),
            Payment.currency.label("currency"),
            func.min(Payment.succeeded_at).label("paid_at"),
            func.max(Payment.amount).label("paid_amount"),
        )
        .where(
            Payment.status == PaymentStatus.SUCCEEDED,
            Payment.succeeded_at >= period_start,
            Payment.succeeded_at < period_end,
        )
        .group_by(Payment.order_id, Payment.currency)
        .subquery()
    )
    items = (
        select(
            OrderItem.order_id.label("order_id"),
            func.sum(OrderItem.line_total_amount).label("revenue"),
            func.sum(OrderItem.line_cost_amount).label("cost"),
        )
        .group_by(OrderItem.order_id)
        .subquery()
    )
    statement = (
        select(
            Order.id,
            Order.created_at,
            paid.c.paid_at,
            Order.status,
            Order.payment_method,
            paid.c.currency,
            Order.total_amount,
            paid.c.paid_amount,
            Order.delivery_amount,
            items.c.revenue,
            items.c.cost,
        )
        .join(paid, paid.c.order_id == Order.id)
        .join(items, items.c.order_id == Order.id)
        .order_by(paid.c.paid_at, Order.id)
        .limit(max_orders + 1)
    )
    rows = (await session.execute(statement)).all()
    if len(rows) > max_orders:
        raise AuditReportTooLargeError("Too many paid orders for one report")
    return tuple(
        PaidOrderAuditRow(
            order_id=order_id,
            created_at=created_at.astimezone(UTC),
            paid_at=paid_at.astimezone(UTC),
            order_status=order_status.value,
            payment_method=payment_method.value,
            currency=currency,
            order_total_amount=int(order_total),
            paid_amount=int(paid_amount),
            delivery_amount=int(delivery_amount),
            items_revenue_amount=int(revenue),
            items_cost_amount=int(cost),
        )
        for (
            order_id,
            created_at,
            paid_at,
            order_status,
            payment_method,
            currency,
            order_total,
            paid_amount,
            delivery_amount,
            revenue,
            cost,
        ) in rows
    )


async def get_analytics_overview(
    session: AsyncSession,
    *,
    period_start: datetime,
    period_end: datetime,
    top_variants_limit: int = 5,
    low_stock_limit: int = 5,
) -> AnalyticsOverview:
    if period_start.tzinfo is None or period_start.utcoffset() is None:
        raise ValueError("period_start must be timezone-aware")
    if period_end.tzinfo is None or period_end.utcoffset() is None:
        raise ValueError("period_end must be timezone-aware")
    if period_start >= period_end:
        raise ValueError("period_start must be before period_end")
    if top_variants_limit <= 0 or low_stock_limit <= 0:
        raise ValueError("limits must be positive")

    period_filter = (Order.created_at >= period_start, Order.created_at < period_end)
    orders_created_count = int(
        (
            await session.scalar(
                select(func.count()).select_from(Order).where(*period_filter)
            )
        )
        or 0
    )
    orders_canceled_count = int(
        (
            await session.scalar(
                select(func.count())
                .select_from(Order)
                .where(
                    Order.canceled_at >= period_start,
                    Order.canceled_at < period_end,
                    Order.status == OrderStatus.CANCELED,
                )
            )
        )
        or 0
    )

    status_counts = dict(
        (
            await session.execute(
                select(Order.status, func.count())
                .where(
                    Order.status.in_(
                        (OrderStatus.PENDING_REVIEW, OrderStatus.AWAITING_PAYMENT)
                    )
                )
                .group_by(Order.status)
            )
        ).all()
    )

    paid_payments = (
        select(
            Payment.order_id.label("order_id"),
            Payment.currency.label("currency"),
            func.max(Payment.amount).label("paid_amount"),
        )
        .where(
            Payment.status == PaymentStatus.SUCCEEDED,
            Payment.succeeded_at >= period_start,
            Payment.succeeded_at < period_end,
        )
        # A completed order has one successful payment. Grouping prevents a
        # malformed duplicate provider event from inflating the audit report.
        .group_by(Payment.order_id, Payment.currency)
        .subquery()
    )
    paid_order_ids = select(paid_payments.c.order_id).subquery()
    money_rows = (
        await session.execute(
            select(
                paid_payments.c.currency,
                func.coalesce(func.sum(paid_payments.c.paid_amount), 0),
                func.count(distinct(paid_payments.c.order_id)),
            )
            .group_by(paid_payments.c.currency)
            .order_by(paid_payments.c.currency)
        )
    ).all()
    item_totals_by_currency = {
        currency: (int(revenue), int(cost))
        for currency, revenue, cost in (
            await session.execute(
                select(
                    OrderItem.currency,
                    func.coalesce(func.sum(OrderItem.line_total_amount), 0),
                    func.coalesce(func.sum(OrderItem.line_cost_amount), 0),
                )
                .join(paid_order_ids, paid_order_ids.c.order_id == OrderItem.order_id)
                .group_by(OrderItem.currency)
            )
        ).all()
    }
    money = tuple(
        AnalyticsMoneySummary(
            currency=currency,
            paid_amount=int(paid_amount),
            items_revenue_amount=item_totals_by_currency.get(currency, (0, 0))[0],
            items_cost_amount=item_totals_by_currency.get(currency, (0, 0))[1],
            items_profit_amount=(
                item_totals_by_currency.get(currency, (0, 0))[0]
                - item_totals_by_currency.get(currency, (0, 0))[1]
            ),
            paid_orders_count=int(paid_orders_count),
        )
        for currency, paid_amount, paid_orders_count in money_rows
    )

    top_variant_rows = (
        await session.execute(
            select(
                OrderItem.sku,
                OrderItem.product_title,
                OrderItem.variant_title,
                OrderItem.currency,
                func.sum(OrderItem.quantity),
                func.sum(OrderItem.line_total_amount),
                func.sum(OrderItem.line_cost_amount),
            )
            .join(paid_order_ids, paid_order_ids.c.order_id == OrderItem.order_id)
            .group_by(
                OrderItem.sku,
                OrderItem.product_title,
                OrderItem.variant_title,
                OrderItem.currency,
            )
            .order_by(func.sum(OrderItem.line_total_amount).desc(), OrderItem.sku)
            .limit(top_variants_limit)
        )
    ).all()
    top_variants = tuple(
        AnalyticsTopVariant(
            sku=sku,
            product_title=product_title,
            variant_title=variant_title,
            currency=currency,
            quantity=int(quantity),
            revenue_amount=int(revenue_amount),
            cost_amount=int(cost_amount),
        )
        for (
            sku,
            product_title,
            variant_title,
            currency,
            quantity,
            revenue_amount,
            cost_amount,
        ) in top_variant_rows
    )

    low_stock_rows = (
        await session.execute(
            select(
                ProductVariant.sku,
                Product.title,
                ProductVariant.title,
                ProductVariant.stock_quantity,
                ProductVariant.reserved_quantity,
                (ProductVariant.stock_quantity - ProductVariant.reserved_quantity),
            )
            .join(Product, Product.id == ProductVariant.product_id)
            .where(Product.is_active.is_(True), ProductVariant.is_active.is_(True))
            .order_by(
                (ProductVariant.stock_quantity - ProductVariant.reserved_quantity),
                ProductVariant.sku,
            )
            .limit(low_stock_limit)
        )
    ).all()
    low_stock_variants = tuple(
        AnalyticsLowStockVariant(
            sku=sku,
            product_title=product_title,
            variant_title=variant_title,
            stock_quantity=int(stock_quantity),
            reserved_quantity=int(reserved_quantity),
            available_quantity=int(available_quantity),
        )
        for (
            sku,
            product_title,
            variant_title,
            stock_quantity,
            reserved_quantity,
            available_quantity,
        ) in low_stock_rows
    )

    return AnalyticsOverview(
        period_start=period_start,
        period_end=period_end,
        orders_created_count=orders_created_count,
        orders_canceled_count=orders_canceled_count,
        pending_review_count=int(status_counts.get(OrderStatus.PENDING_REVIEW, 0)),
        awaiting_payment_count=int(status_counts.get(OrderStatus.AWAITING_PAYMENT, 0)),
        money=money,
        top_variants=top_variants,
        low_stock_variants=low_stock_variants,
    )
