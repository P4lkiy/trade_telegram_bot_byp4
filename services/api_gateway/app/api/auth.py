from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.core.config import settings
from app.security.telegram_init_data import (
    TelegramInitDataError,
    validate_telegram_init_data,
)


router = APIRouter(prefix="/auth", tags=["auth"])


class TelegramMiniAppAuthRequest(BaseModel):
    init_data: str


class TelegramMiniAppAuthResponse(BaseModel):
    telegram_user_id: int
    first_name: str | None = None
    username: str | None = None


@router.post(
    "/telegram-miniapp",
    response_model=TelegramMiniAppAuthResponse,
    status_code=status.HTTP_200_OK,
)
async def authenticate_telegram_miniapp(
    payload: TelegramMiniAppAuthRequest,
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

    return TelegramMiniAppAuthResponse(
        telegram_user_id=validated_data.user["id"],
        first_name=validated_data.user.get("first_name"),
        username=validated_data.user.get("username"),
    )
