from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_miniapp_session
from app.db.models.user import AccessStatus, AgeStatus
from app.db.session import get_db_session
from app.security.session import MiniAppSession
from app.services.users import get_user_by_telegram_user_id

router = APIRouter(tags=["users"])


class CurrentUserResponse(BaseModel):
    telegram_user_id: int
    access_status: AccessStatus
    age_status: AgeStatus


@router.get("/me", response_model=CurrentUserResponse)
async def get_current_user(
    miniapp_session: Annotated[
        MiniAppSession,
        Depends(get_current_miniapp_session),
    ],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CurrentUserResponse:
    try:
        user = await get_user_by_telegram_user_id(
            session=db_session,
            telegram_user_id=miniapp_session.telegram_user_id,
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return CurrentUserResponse(
        telegram_user_id=user.telegram_user_id,
        access_status=user.access_status,
        age_status=user.age_status,
    )
