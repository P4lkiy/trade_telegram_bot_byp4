from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_miniapp_session
from app.core.config import settings
from app.db.models.user import AccessStatus, AgeStatus
from app.db.session import get_db_session
from app.security.rate_limit import build_rate_limit_dependency
from app.security.session import MiniAppSession
from app.services.access_codes import (
    AccessCodeRedemptionError,
    redeem_access_code,
)

router = APIRouter(prefix="/access-codes", tags=["access-codes"])
redeem_access_code_rate_limit = build_rate_limit_dependency(
    bucket="access-code-redeem",
    limit=settings.rate_limit_access_code_redeem_requests,
    window_seconds=settings.rate_limit_access_code_redeem_window_seconds,
)


class RedeemAccessCodeRequest(BaseModel):
    access_code: str


class RedeemAccessCodeResponse(BaseModel):
    access_status: AccessStatus
    age_status: AgeStatus


@router.post(
    "/redeem",
    response_model=RedeemAccessCodeResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(redeem_access_code_rate_limit)],
)
async def redeem_current_user_access_code(
    payload: RedeemAccessCodeRequest,
    miniapp_session: Annotated[
        MiniAppSession,
        Depends(get_current_miniapp_session),
    ],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> RedeemAccessCodeResponse:
    try:
        redeemed = await redeem_access_code(
            session=db_session,
            access_code=payload.access_code,
            telegram_user_id=miniapp_session.telegram_user_id,
            hmac_secret=settings.access_code_hmac_secret,
        )
        await db_session.commit()
    except AccessCodeRedemptionError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or unavailable access code",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return RedeemAccessCodeResponse(
        access_status=redeemed.user.access_status,
        age_status=redeemed.user.age_status,
    )
