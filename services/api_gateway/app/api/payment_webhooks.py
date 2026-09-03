from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db_session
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


class MockPaymentWebhookPayload(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    provider_payment_id: str = Field(min_length=1, max_length=256)
    status: Literal["succeeded"]
    amount: int = Field(gt=0)
    currency: str = Field(min_length=3, max_length=3)


class PaymentWebhookResponse(BaseModel):
    ok: bool = True
    is_duplicate: bool


router = APIRouter(prefix="/webhooks/payments", tags=["payment-webhooks"])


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
    except (PaymentReservationIntegrityError, SQLAlchemyError) as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return PaymentWebhookResponse(is_duplicate=result.is_duplicate)
