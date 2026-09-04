from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db_session
from app.security.rate_limit import build_rate_limit_dependency
from app.security.session import create_miniapp_session_token
from app.security.telegram_init_data import (
    TelegramInitDataError,
    validate_telegram_init_data,
)
from app.services.users import upsert_telegram_user

router = APIRouter(prefix="/auth", tags=["auth"])
authenticate_miniapp_rate_limit = build_rate_limit_dependency(
    bucket="miniapp-auth",
    limit=settings.rate_limit_auth_requests,
    window_seconds=settings.rate_limit_auth_window_seconds,
)


class TelegramMiniAppAuthRequest(BaseModel):
    init_data: str


class TelegramMiniAppAuthResponse(BaseModel):
    telegram_user_id: int
    first_name: str | None = None
    username: str | None = None
    session_token: str
    expires_in_seconds: int


@router.post(
    "/telegram-miniapp",
    response_model=TelegramMiniAppAuthResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(authenticate_miniapp_rate_limit)],
)
async def authenticate_telegram_miniapp(
    payload: TelegramMiniAppAuthRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TelegramMiniAppAuthResponse:
    try:
        validated_data = validate_telegram_init_data(
            init_data=payload.init_data,
            bot_token=settings.customer_bot_token,
        )
    except TelegramInitDataError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Telegram Mini App data",
        ) from error

    try:
        await upsert_telegram_user(
            session=db_session,
            telegram_user_id=validated_data.user["id"],
            telegram_username=validated_data.user.get("username"),
            first_name=validated_data.user.get("first_name"),
            last_name=validated_data.user.get("last_name"),
            language_code=validated_data.user.get("language_code"),
        )
        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    session_token = create_miniapp_session_token(
        telegram_user_id=validated_data.user["id"],
        secret=settings.miniapp_session_secret,
        ttl_seconds=settings.miniapp_session_ttl_seconds,
    )

    return TelegramMiniAppAuthResponse(
        telegram_user_id=validated_data.user["id"],
        first_name=validated_data.user.get("first_name"),
        username=validated_data.user.get("username"),
        session_token=session_token,
        expires_in_seconds=settings.miniapp_session_ttl_seconds,
    )
