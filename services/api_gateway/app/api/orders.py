from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_activated_user
from app.core.config import settings
from app.db.models.delivery import DeliveryMethodKind, DeliveryStatus
from app.db.models.order import OrderStatus
from app.db.models.user import User
from app.db.session import get_db_session
from app.services.orders import (
    CheckoutCartEmptyError,
    CheckoutCurrencyMismatchError,
    CheckoutDeliveryMethodUnavailableError,
    CheckoutItemQuantityError,
    CheckoutItemUnavailableError,
    CheckoutResult,
    checkout_cart,
)

router = APIRouter(prefix="/orders", tags=["orders"])


class CheckoutRequest(BaseModel):
    delivery_method_id: UUID


class CheckoutItemResponse(BaseModel):
    product_variant_id: UUID
    product_title: str
    variant_title: str
    quantity: int
    unit_price_amount: int
    line_total_amount: int
    currency: str


class CheckoutDeliveryResponse(BaseModel):
    id: UUID
    method_code: str
    method_kind: DeliveryMethodKind
    method_title: str
    status: DeliveryStatus
    price_amount: int
    currency: str


class CheckoutResponse(BaseModel):
    id: UUID
    status: OrderStatus
    currency: str
    items_total_amount: int
    delivery_amount: int
    total_amount: int
    reservation_expires_at: datetime
    items: list[CheckoutItemResponse]
    delivery: CheckoutDeliveryResponse


def build_checkout_response(result: CheckoutResult) -> CheckoutResponse:
    return CheckoutResponse(
        id=result.order.id,
        status=result.order.status,
        currency=result.order.currency,
        items_total_amount=result.order.items_total_amount,
        delivery_amount=result.order.delivery_amount,
        total_amount=result.order.total_amount,
        reservation_expires_at=result.order.reservation_expires_at,
        items=[
            CheckoutItemResponse(
                product_variant_id=item.product_variant_id,
                product_title=item.product_title,
                variant_title=item.variant_title,
                quantity=item.quantity,
                unit_price_amount=item.unit_price_amount,
                line_total_amount=item.line_total_amount,
                currency=item.currency,
            )
            for item in result.items
        ],
        delivery=CheckoutDeliveryResponse(
            id=result.delivery.id,
            method_code=result.delivery.method_code,
            method_kind=result.delivery.method_kind,
            method_title=result.delivery.method_title,
            status=result.delivery.status,
            price_amount=result.delivery.price_amount,
            currency=result.delivery.currency,
        ),
    )


@router.post("/checkout", response_model=CheckoutResponse, status_code=201)
async def checkout_current_cart(
    payload: CheckoutRequest,
    response: Response,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    current_user: Annotated[
        User,
        Depends(get_current_activated_user),
    ],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CheckoutResponse:
    try:
        result = await checkout_cart(
            session=db_session,
            user_id=current_user.id,
            delivery_method_id=payload.delivery_method_id,
            idempotency_key=idempotency_key,
            reservation_ttl_seconds=settings.order_reservation_ttl_seconds,
        )
        await db_session.commit()
    except CheckoutCartEmptyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cart is empty",
        ) from error
    except CheckoutDeliveryMethodUnavailableError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Delivery method is unavailable",
        ) from error
    except (CheckoutItemUnavailableError, CheckoutItemQuantityError) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cart contains unavailable items",
        ) from error
    except CheckoutCurrencyMismatchError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Checkout currencies do not match",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if result.is_idempotent_replay:
        response.status_code = status.HTTP_200_OK

    return build_checkout_response(result)
