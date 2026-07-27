from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.dependencies import get_current_miniapp_session
from app.security.session import MiniAppSession

router = APIRouter(tags=["users"])


class CurrentUserResponse(BaseModel):
    telegram_user_id: int


@router.get("/me", response_model=CurrentUserResponse)
async def get_current_user(
    session: Annotated[MiniAppSession, Depends(get_current_miniapp_session)],
) -> CurrentUserResponse:
    return CurrentUserResponse(
        telegram_user_id=session.telegram_user_id,
    )
