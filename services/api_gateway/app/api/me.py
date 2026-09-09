from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_miniapp_session
from app.core.config import settings
from app.db.models.user import AccessStatus, AgeStatus, PreferredLanguage
from app.db.session import get_db_session
from app.security.session import MiniAppSession
from app.services.users import (
    get_user_by_telegram_user_id,
    set_user_order_notifications_enabled,
    set_user_preferred_language,
)

router = APIRouter(tags=["users"])


class CurrentUserResponse(BaseModel):
    telegram_user_id: int
    access_status: AccessStatus
    age_status: AgeStatus
    age_verification_required: bool
    preferred_language: PreferredLanguage
    order_notifications_enabled: bool


class UpdatePreferredLanguageRequest(BaseModel):
    preferred_language: PreferredLanguage


class UpdateNotificationPreferencesRequest(BaseModel):
    order_notifications_enabled: bool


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
        age_verification_required=settings.age_verification_enabled,
        preferred_language=user.preferred_language,
        order_notifications_enabled=user.order_notifications_enabled,
    )


@router.patch("/me/preferred-language", response_model=CurrentUserResponse)
async def update_preferred_language(
    payload: UpdatePreferredLanguageRequest,
    miniapp_session: Annotated[
        MiniAppSession,
        Depends(get_current_miniapp_session),
    ],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CurrentUserResponse:
    try:
        user = await set_user_preferred_language(
            session=db_session,
            telegram_user_id=miniapp_session.telegram_user_id,
            preferred_language=payload.preferred_language,
        )
        if user is None:
            await db_session.rollback()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Bearer"},
            )

        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return CurrentUserResponse(
        telegram_user_id=user.telegram_user_id,
        access_status=user.access_status,
        age_status=user.age_status,
        age_verification_required=settings.age_verification_enabled,
        preferred_language=user.preferred_language,
        order_notifications_enabled=user.order_notifications_enabled,
    )


@router.patch("/me/notification-preferences", response_model=CurrentUserResponse)
async def update_notification_preferences(
    payload: UpdateNotificationPreferencesRequest,
    miniapp_session: Annotated[
        MiniAppSession,
        Depends(get_current_miniapp_session),
    ],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CurrentUserResponse:
    try:
        user = await set_user_order_notifications_enabled(
            session=db_session,
            telegram_user_id=miniapp_session.telegram_user_id,
            enabled=payload.order_notifications_enabled,
        )
        if user is None:
            await db_session.rollback()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Bearer"},
            )

        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return CurrentUserResponse(
        telegram_user_id=user.telegram_user_id,
        access_status=user.access_status,
        age_status=user.age_status,
        age_verification_required=settings.age_verification_enabled,
        preferred_language=user.preferred_language,
        order_notifications_enabled=user.order_notifications_enabled,
    )
