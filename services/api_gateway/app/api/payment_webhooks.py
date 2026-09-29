import hmac
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.api.payment_mode import require_online_payments_enabled
from app.db.models.notification import NotificationEventType
from app.db.session import get_db_session
from app.payment_providers.base import PaymentProviderError
from app.payment_providers.crypto_pay import parse_fiat_minor_amount
from app.security.crypto_pay_webhook import (
    CRYPTO_PAY_SIGNATURE_HEADER,
    verify_crypto_pay_webhook_signature,
)
from app.security.mock_payment_webhook import (
    MOCK_PAYMENT_SIGNATURE_HEADER,
    verify_mock_payment_signature,
)
from app.services.payments import (
    PaymentReservationIntegrityError,
    PaymentWebhookNotFoundError,
    PaymentWebhookOrderUnavailableError,
    PaymentWebhookValidationError,
    mark_payment_succeeded,
)
from app.services.payment_webhooks import (
    mark_payment_webhook_event_for_manual_review,
    mark_payment_webhook_event_processed,
    record_payment_webhook_event,
)
from app.services.order_notifications import (
    OrderNotificationRecipientNotFoundError,
    enqueue_customer_order_notification,
)


class MockPaymentWebhookPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    provider_payment_id: str = Field(min_length=1, max_length=256)
    status: Literal["succeeded"]
    amount: int = Field(gt=0)
    currency: str = Field(min_length=3, max_length=3)


class PaymentWebhookResponse(BaseModel):
    ok: bool = True
    is_duplicate: bool


class CryptoPayInvoiceWebhookPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, str_to_upper=True)

    invoice_id: int = Field(gt=0)
    currency_type: Literal["fiat"]
    fiat: str = Field(min_length=3, max_length=3)
    amount: str = Field(min_length=1, max_length=32)
    status: Literal["paid"]
    payload: UUID
    paid_at: datetime | None = None


class CryptoPayWebhookPayload(BaseModel):
    update_type: Literal["invoice_paid"]
    request_date: datetime
    payload: CryptoPayInvoiceWebhookPayload


router = APIRouter(
    prefix="/webhooks/payments",
    tags=["payment-webhooks"],
    dependencies=[Depends(require_online_payments_enabled)],
)


def get_crypto_pay_webhook_configuration() -> tuple[str, str]:
    if (
        settings.crypto_pay_api_token is None
        or settings.crypto_pay_webhook_path_secret is None
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        )

    return (
        settings.crypto_pay_api_token.get_secret_value(),
        settings.crypto_pay_webhook_path_secret.get_secret_value(),
    )


@router.post("/mock", response_model=PaymentWebhookResponse)
async def mock_payment_webhook(
    request: Request,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    signature: Annotated[
        str | None,
        Header(alias=MOCK_PAYMENT_SIGNATURE_HEADER),
    ] = None,
) -> PaymentWebhookResponse:
    raw_payload = await request.body()
    verify_mock_payment_signature(
        payload=raw_payload,
        received_signature=signature,
        expected_secret=settings.mock_payment_webhook_secret.get_secret_value(),
    )

    try:
        payload = MockPaymentWebhookPayload.model_validate_json(raw_payload)
    except ValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid payment webhook payload",
        ) from error

    try:
        result = await mark_payment_succeeded(
            session=db_session,
            provider="mock",
            provider_payment_id=payload.provider_payment_id,
            amount=payload.amount,
            currency=payload.currency,
            now=datetime.now(UTC),
        )
        if not result.is_duplicate:
            await enqueue_customer_order_notification(
                session=db_session,
                order=result.order,
                event_type=NotificationEventType.ORDER_PAID,
            )
        await db_session.commit()
    except (
        PaymentWebhookValidationError,
        PaymentWebhookOrderUnavailableError,
    ) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payment confirmation is invalid",
        ) from error
    except PaymentWebhookNotFoundError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error
    except (
        OrderNotificationRecipientNotFoundError,
        PaymentReservationIntegrityError,
        SQLAlchemyError,
    ) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return PaymentWebhookResponse(is_duplicate=result.is_duplicate)


@router.post("/crypto-pay/{webhook_path_secret}", response_model=PaymentWebhookResponse)
async def crypto_pay_webhook(
    webhook_path_secret: str,
    request: Request,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    signature: Annotated[
        str | None,
        Header(alias=CRYPTO_PAY_SIGNATURE_HEADER),
    ] = None,
) -> PaymentWebhookResponse:
    api_token, expected_path_secret = get_crypto_pay_webhook_configuration()
    if not hmac.compare_digest(webhook_path_secret, expected_path_secret):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not found",
        )

    raw_payload = await request.body()
    verify_crypto_pay_webhook_signature(
        payload=raw_payload,
        received_signature=signature,
        api_token=api_token,
    )

    try:
        payload = CryptoPayWebhookPayload.model_validate_json(raw_payload)
        amount = parse_fiat_minor_amount(
            amount=payload.payload.amount,
            currency=payload.payload.fiat,
        )
        if payload.payload.paid_at is not None and (
            payload.payload.paid_at.tzinfo is None
            or payload.payload.paid_at.utcoffset() is None
        ):
            raise ValueError("Crypto Pay paid_at must be timezone-aware")
    except (PaymentProviderError, ValidationError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid payment webhook payload",
        ) from error

    try:
        now = datetime.now(UTC)
        recorded_event = await record_payment_webhook_event(
            session=db_session,
            provider="crypto_pay",
            provider_payment_id=str(payload.payload.invoice_id),
            event_type=payload.update_type,
            expected_payment_id=payload.payload.payload,
            amount=amount,
            currency=payload.payload.fiat,
            provider_paid_at=payload.payload.paid_at,
        )
        if recorded_event.is_duplicate:
            await db_session.commit()
            return PaymentWebhookResponse(is_duplicate=True)

        result = await mark_payment_succeeded(
            session=db_session,
            provider="crypto_pay",
            provider_payment_id=str(payload.payload.invoice_id),
            amount=amount,
            currency=payload.payload.fiat,
            expected_payment_id=payload.payload.payload,
            provider_paid_at=payload.payload.paid_at,
            now=now,
        )
        await mark_payment_webhook_event_processed(
            session=db_session,
            event=recorded_event.event,
            payment=result.payment,
            order=result.order,
            now=now,
        )
        if not result.is_duplicate:
            await enqueue_customer_order_notification(
                session=db_session,
                order=result.order,
                event_type=NotificationEventType.ORDER_PAID,
            )
        await db_session.commit()
    except (
        PaymentWebhookValidationError,
        PaymentWebhookOrderUnavailableError,
        PaymentWebhookNotFoundError,
    ) as error:
        review_reason = {
            PaymentWebhookValidationError: "payment_validation_failed",
            PaymentWebhookOrderUnavailableError: "order_unavailable",
            PaymentWebhookNotFoundError: "payment_not_found",
        }[type(error)]
        await mark_payment_webhook_event_for_manual_review(
            session=db_session,
            event=recorded_event.event,
            review_reason=review_reason,
            now=now,
        )
        await db_session.commit()
        return PaymentWebhookResponse(is_duplicate=False)
    except (
        OrderNotificationRecipientNotFoundError,
        PaymentReservationIntegrityError,
        SQLAlchemyError,
    ) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return PaymentWebhookResponse(is_duplicate=result.is_duplicate)
