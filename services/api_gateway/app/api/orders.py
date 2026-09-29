from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_activated_user
from app.api.payment_mode import require_online_payments_enabled
from app.core.config import settings
from app.db.models.delivery import DeliveryMethodKind, DeliveryStatus
from app.db.models.order import OrderPaymentMethod, OrderStatus
from app.db.models.notification import NotificationEventType
from app.db.models.payment import Payment, PaymentStatus
from app.db.models.user import User
from app.db.session import get_db_session
from app.payment_providers.registry import (
    PaymentProviderNotConfiguredError,
    get_payment_provider,
)
from app.payment_providers.base import (
    PaymentProviderCreationUncertainError,
    PaymentProviderError,
    ProviderPaymentCreateRequest,
)
from app.security.rate_limit import build_rate_limit_dependency
from app.services.orders import (
    CheckoutCartEmptyError,
    CheckoutCurrencyMismatchError,
    CheckoutDeliveryDetails,
    CheckoutDeliveryDetailsError,
    CheckoutDeliveryMethodUnavailableError,
    CheckoutDeliveryPiiConfigurationError,
    CheckoutItemQuantityError,
    CheckoutItemUnavailableError,
    CheckoutResult,
    checkout_cart,
)
from app.services.order_notifications import enqueue_admin_order_notifications
from app.services.payments import (
    PaymentCreationStateError,
    PaymentCreationUnavailableError,
    OrderPaymentUnavailableError,
    complete_payment_creation,
    fail_payment_creation,
    prepare_payment,
)


class CheckoutDeliveryDetailsRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    recipient_name: str | None = Field(default=None, min_length=1, max_length=256)
    recipient_phone: str | None = Field(default=None, min_length=1, max_length=64)
    address: str | None = Field(default=None, min_length=1, max_length=2000)
    pickup_point_code: str | None = Field(default=None, min_length=1, max_length=128)


class CheckoutRequest(BaseModel):
    delivery_method_id: UUID
    delivery: CheckoutDeliveryDetailsRequest
    payment_method: OrderPaymentMethod


router = APIRouter(prefix="/orders", tags=["orders"])
checkout_rate_limit = build_rate_limit_dependency(
    bucket="checkout",
    limit=settings.rate_limit_checkout_requests,
    window_seconds=settings.rate_limit_checkout_window_seconds,
)
create_payment_rate_limit = build_rate_limit_dependency(
    bucket="payment-create",
    limit=settings.rate_limit_payment_requests,
    window_seconds=settings.rate_limit_payment_window_seconds,
)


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
    pickup_point_code: str | None


class CheckoutResponse(BaseModel):
    id: UUID
    status: OrderStatus
    payment_method: OrderPaymentMethod
    currency: str
    items_total_amount: int
    delivery_amount: int
    total_amount: int
    reservation_expires_at: datetime
    created_at: datetime
    items: list[CheckoutItemResponse]
    delivery: CheckoutDeliveryResponse


class PaymentResponse(BaseModel):
    id: UUID
    status: PaymentStatus
    provider: str
    amount: int
    currency: str
    payment_url: str


def build_checkout_response(result: CheckoutResult) -> CheckoutResponse:
    return CheckoutResponse(
        id=result.order.id,
        status=result.order.status,
        payment_method=result.order.payment_method,
        currency=result.order.currency,
        items_total_amount=result.order.items_total_amount,
        delivery_amount=result.order.delivery_amount,
        total_amount=result.order.total_amount,
        reservation_expires_at=result.order.reservation_expires_at,
        created_at=result.order.created_at,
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
            pickup_point_code=result.delivery.pickup_point_code,
        ),
    )


def build_payment_response(payment: Payment) -> PaymentResponse:
    if payment.payment_url is None:
        raise RuntimeError("Pending payment URL is missing")

    return PaymentResponse(
        id=payment.id,
        status=payment.status,
        provider=payment.provider,
        amount=payment.amount,
        currency=payment.currency,
        payment_url=payment.payment_url,
    )


@router.post(
    "/checkout",
    response_model=CheckoutResponse,
    status_code=201,
    dependencies=[Depends(checkout_rate_limit)],
)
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
    if (
        settings.cash_only_enabled
        and payload.payment_method is not OrderPaymentMethod.CASH
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Only cash payment is available",
        )

    try:
        result = await checkout_cart(
            session=db_session,
            user_id=current_user.id,
            delivery_method_id=payload.delivery_method_id,
            idempotency_key=idempotency_key,
            reservation_ttl_seconds=settings.order_reservation_ttl_seconds,
            delivery_details=CheckoutDeliveryDetails(
                recipient_name=payload.delivery.recipient_name,
                recipient_phone=payload.delivery.recipient_phone,
                address=payload.delivery.address,
                pickup_point_code=payload.delivery.pickup_point_code,
            ),
            delivery_pii_encryption_key=(
                settings.delivery_pii_encryption_key.get_secret_value()
                if settings.delivery_pii_encryption_key is not None
                else None
            ),
            payment_method=payload.payment_method,
            cash_reservation_ttl_seconds=(settings.cash_order_reservation_ttl_seconds),
        )
        if not result.is_idempotent_replay:
            await enqueue_admin_order_notifications(
                session=db_session,
                order=result.order,
                event_type=NotificationEventType.ORDER_PENDING_REVIEW,
                admin_telegram_user_ids=settings.admin_telegram_user_ids,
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
    except CheckoutDeliveryDetailsError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Delivery details are invalid",
        ) from error
    except CheckoutDeliveryPiiConfigurationError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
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


@router.post(
    "/{order_id}/payment",
    response_model=PaymentResponse,
    status_code=201,
    dependencies=[
        Depends(require_online_payments_enabled),
        Depends(create_payment_rate_limit),
    ],
)
async def create_order_payment(
    order_id: UUID,
    response: Response,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    current_user: Annotated[
        User,
        Depends(get_current_activated_user),
    ],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> PaymentResponse:
    try:
        provider = get_payment_provider(settings.payment_provider)
        preparation = await prepare_payment(
            session=db_session,
            user_id=current_user.id,
            order_id=order_id,
            idempotency_key=idempotency_key,
            provider_code=provider.code,
            now=datetime.now(UTC),
        )
        await db_session.commit()
    except (OrderPaymentUnavailableError, PaymentCreationUnavailableError) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Order is unavailable for payment",
        ) from error
    except PaymentProviderNotConfiguredError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if not preparation.requires_provider_creation:
        response.status_code = status.HTTP_200_OK
        return build_payment_response(preparation.payment)

    provider_request = ProviderPaymentCreateRequest(
        payment_id=preparation.payment.id,
        order_id=preparation.payment.order_id,
        amount=preparation.payment.amount,
        currency=preparation.payment.currency,
        reservation_expires_at=preparation.reservation_expires_at,
    )

    try:
        if preparation.is_reused_payment:
            provider_result = await provider.recover_payment(provider_request)
            if provider_result is None:
                raise PaymentProviderCreationUncertainError(
                    "Payment creation is still being recovered",
                )
        else:
            provider_result = await provider.create_payment(provider_request)
    except PaymentProviderCreationUncertainError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Payment creation is still being processed",
        ) from error
    except PaymentProviderError as error:
        if preparation.is_reused_payment:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Payment creation is still being processed",
            ) from error

        try:
            await fail_payment_creation(
                session=db_session,
                payment_id=preparation.payment.id,
                failure_code="provider_unavailable",
                now=datetime.now(UTC),
            )
            await db_session.commit()
        except (PaymentCreationStateError, SQLAlchemyError) as failure_error:
            await db_session.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Service temporarily unavailable",
            ) from failure_error

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    try:
        completion = await complete_payment_creation(
            session=db_session,
            payment_id=preparation.payment.id,
            provider_result=provider_result,
            now=datetime.now(UTC),
        )
        await db_session.commit()
    except (PaymentCreationStateError, SQLAlchemyError) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if not completion.order_is_available:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Order is unavailable for payment",
        )

    if preparation.is_reused_payment:
        response.status_code = status.HTTP_200_OK

    return build_payment_response(completion.payment)
