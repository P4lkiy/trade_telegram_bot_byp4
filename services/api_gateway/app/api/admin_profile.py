from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_actor import AdminActorRequest
from app.api.dependencies import require_admin_bot_internal_auth
from app.core.config import settings
from app.db.session import get_db_session
from app.services.users import upsert_telegram_user

router = APIRouter(
    prefix="/internal/admin/profile",
    tags=["internal-admin-profile"],
    dependencies=[Depends(require_admin_bot_internal_auth)],
)


class AdminProfileRequest(BaseModel):
    admin: AdminActorRequest


class UpdateAdminNotificationsRequest(AdminProfileRequest):
    enabled: bool


class AdminProfileResponse(BaseModel):
    telegram_user_id: int
    telegram_username: str | None
    first_name: str | None
    last_name: str | None
    admin_order_notifications_enabled: bool


async def save_admin_profile(
    *,
    admin: AdminActorRequest,
    db_session: AsyncSession,
    enabled: bool | None = None,
) -> AdminProfileResponse:
    if admin.telegram_user_id not in settings.admin_telegram_user_ids:
        raise HTTPException(status_code=403, detail="Administrator is not allowed")
    try:
        user = await upsert_telegram_user(
            session=db_session,
            telegram_user_id=admin.telegram_user_id,
            telegram_username=admin.telegram_username,
            first_name=admin.first_name,
            last_name=admin.last_name,
            language_code=admin.language_code,
        )
        if enabled is not None:
            user.admin_order_notifications_enabled = enabled
        response = AdminProfileResponse(
            telegram_user_id=user.telegram_user_id,
            telegram_username=user.telegram_username,
            first_name=user.first_name,
            last_name=user.last_name,
            admin_order_notifications_enabled=user.admin_order_notifications_enabled,
        )
        await db_session.commit()
        return response
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error


@router.post("", response_model=AdminProfileResponse)
async def get_admin_profile(
    payload: AdminProfileRequest,
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminProfileResponse:
    response.headers["Cache-Control"] = "no-store"
    return await save_admin_profile(admin=payload.admin, db_session=db_session)


@router.patch("/notifications", response_model=AdminProfileResponse)
async def set_admin_notifications(
    payload: UpdateAdminNotificationsRequest,
    response: Response,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminProfileResponse:
    response.headers["Cache-Control"] = "no-store"
    return await save_admin_profile(
        admin=payload.admin, db_session=db_session, enabled=payload.enabled
    )
