from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_admin_bot_internal_auth
from app.core.config import settings
from app.db.models.access_code import AccessCodeStatus
from app.db.session import get_db_session
from app.services.access_codes import create_access_code
from app.services.users import upsert_telegram_user

router = APIRouter(
    prefix="/internal/admin/access-codes",
    tags=["internal-admin-access-codes"],
    dependencies=[Depends(require_admin_bot_internal_auth)],
)


class AdminActorRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    telegram_user_id: int = Field(gt=0)
    telegram_username: str | None = Field(default=None, max_length=64)
    first_name: str = Field(min_length=1, max_length=128)
    last_name: str | None = Field(default=None, max_length=128)
    language_code: str | None = Field(default=None, max_length=16)


class CreateAccessCodeRequest(BaseModel):
    admin: AdminActorRequest
    expires_in_days: int = Field(default=7, ge=1, le=30)


class CreateAccessCodeResponse(BaseModel):
    id: UUID
    access_code: str
    status: AccessCodeStatus
    expires_at: datetime


@router.post(
    "",
    response_model=CreateAccessCodeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_admin_access_code(
    payload: CreateAccessCodeRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CreateAccessCodeResponse:
    expires_at = datetime.now(UTC) + timedelta(days=payload.expires_in_days)

    try:
        admin = await upsert_telegram_user(
            session=db_session,
            telegram_user_id=payload.admin.telegram_user_id,
            telegram_username=payload.admin.telegram_username,
            first_name=payload.admin.first_name,
            last_name=payload.admin.last_name,
            language_code=payload.admin.language_code,
        )
        created = await create_access_code(
            session=db_session,
            created_by_user_id=admin.id,
            expires_at=expires_at,
            hmac_secret=settings.access_code_hmac_secret,
        )
        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return CreateAccessCodeResponse(
        id=created.access_code.id,
        access_code=created.raw_code,
        status=created.access_code.status,
        expires_at=created.access_code.expires_at,
    )
