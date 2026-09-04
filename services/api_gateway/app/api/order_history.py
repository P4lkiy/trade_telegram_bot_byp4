from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_activated_user
from app.db.models.delivery import DeliveryMethodKind, DeliveryStatus
from app.db.models.order import OrderPaymentMethod, OrderStatus
from app.db.models.payment import PaymentStatus
from app.db.models.user import User
from app.db.session import get_db_session
from app.services.order_history import (
    CustomerOrderDetails,
    OrderHistoryIntegrityError,
    get_customer_order_by_id,
    get_customer_orders,
)


router = APIRouter(prefix="/orders", tags=["order-history"])


class CustomerOrderItemResponse(BaseModel):
    product_variant_id: UUID
    product_title: str
    variant_title: str
    quantity: int
    unit_price_amount: int
    line_total_amount: int
    currency: str


class CustomerOrderDeliveryResponse(BaseModel):
    method_code: str
    method_kind: DeliveryMethodKind
    method_title: str
    status: DeliveryStatus
    price_amount: int
    currency: str
    pickup_point_code: str | None
    tracking_number: str | None


class CustomerOrderPaymentResponse(BaseModel):
    id: UUID
    status: PaymentStatus
    amount: int
    currency: str
    payment_url: str | None


class CustomerOrderSummaryResponse(BaseModel):
    id: UUID
    status: OrderStatus
    payment_method: OrderPaymentMethod
    currency: str
    items_total_amount: int
    delivery_amount: int
    total_amount: int
    reservation_expires_at: datetime
    created_at: datetime
    delivery: CustomerOrderDeliveryResponse
    payment: CustomerOrderPaymentResponse | None


class CustomerOrderDetailsResponse(CustomerOrderSummaryResponse):
    items: list[CustomerOrderItemResponse]


class CustomerOrderListResponse(BaseModel):
    items: list[CustomerOrderSummaryResponse]
    limit: int
    offset: int


def build_customer_order_summary(
    details: CustomerOrderDetails,
) -> CustomerOrderSummaryResponse:
    payment = details.payment

    return CustomerOrderSummaryResponse(
        id=details.order.id,
        status=details.order.status,
        payment_method=details.order.payment_method,
        currency=details.order.currency,
        items_total_amount=details.order.items_total_amount,
        delivery_amount=details.order.delivery_amount,
        total_amount=details.order.total_amount,
        reservation_expires_at=details.order.reservation_expires_at,
        created_at=details.order.created_at,
        delivery=CustomerOrderDeliveryResponse(
            method_code=details.delivery.method_code,
            method_kind=details.delivery.method_kind,
            method_title=details.delivery.method_title,
            status=details.delivery.status,
            price_amount=details.delivery.price_amount,
            currency=details.delivery.currency,
            pickup_point_code=details.delivery.pickup_point_code,
            tracking_number=details.delivery.tracking_number,
        ),
        payment=(
            CustomerOrderPaymentResponse(
                id=payment.id,
                status=payment.status,
                amount=payment.amount,
                currency=payment.currency,
                payment_url=(
                    payment.payment_url
                    if (
                        payment.status is PaymentStatus.PENDING
                        and details.order.status
                        in {
                            OrderStatus.AWAITING_PAYMENT,
                            OrderStatus.PENDING_PAYMENT,
                        }
                        and details.order.reservation_expires_at > datetime.now(UTC)
                    )
                    else None
                ),
            )
            if payment is not None
            else None
        ),
    )


def build_customer_order_details(
    details: CustomerOrderDetails,
) -> CustomerOrderDetailsResponse:
    summary = build_customer_order_summary(details)

    return CustomerOrderDetailsResponse(
        **summary.model_dump(),
        items=[
            CustomerOrderItemResponse(
                product_variant_id=item.product_variant_id,
                product_title=item.product_title,
                variant_title=item.variant_title,
                quantity=item.quantity,
                unit_price_amount=item.unit_price_amount,
                line_total_amount=item.line_total_amount,
                currency=item.currency,
            )
            for item in details.items
        ],
    )


@router.get("", response_model=CustomerOrderListResponse)
async def list_current_user_orders(
    current_user: Annotated[User, Depends(get_current_activated_user)],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CustomerOrderListResponse:
    try:
        details = await get_customer_orders(
            session=db_session,
            user_id=current_user.id,
            limit=limit,
            offset=offset,
        )
    except (OrderHistoryIntegrityError, SQLAlchemyError) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return CustomerOrderListResponse(
        items=[build_customer_order_summary(item) for item in details],
        limit=limit,
        offset=offset,
    )


@router.get("/{order_id}", response_model=CustomerOrderDetailsResponse)
async def get_current_user_order(
    order_id: UUID,
    current_user: Annotated[User, Depends(get_current_activated_user)],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CustomerOrderDetailsResponse:
    try:
        details = await get_customer_order_by_id(
            session=db_session,
            user_id=current_user.id,
            order_id=order_id,
        )
    except (OrderHistoryIntegrityError, SQLAlchemyError) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if details is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    return build_customer_order_details(details)
