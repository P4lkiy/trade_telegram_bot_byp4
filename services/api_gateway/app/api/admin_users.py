from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.admin_actor import AdminActorRequest
from app.api.dependencies import require_admin_bot_internal_auth
from app.db.models.user import AgeStatus, User
from app.db.session import get_db_session
from app.services.age_verification import (
    AgeVerificationStatusError,
    decide_user_age_verification,
)
from app.services.users import upsert_telegram_user

router = APIRouter(
    prefix="/internal/admin/users",
    tags=["internal-admin-users"],
    dependencies=[Depends(require_admin_bot_internal_auth)],
)


class UpdateUserAgeStatusRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    admin: AdminActorRequest
    status: AgeStatus
    reason_code: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        pattern=r"^[a-z0-9_]+$",
    )

    @model_validator(mode="after")
    def validate_decision(self) -> "UpdateUserAgeStatusRequest":
        if self.status is AgeStatus.PENDING:
            raise ValueError("Age status must be verified or rejected")

        if self.status is AgeStatus.REJECTED and self.reason_code is None:
            raise ValueError("reason_code is required for rejected age status")

        return self


class UserAgeStatusResponse(BaseModel):
    telegram_user_id: int
    age_status: AgeStatus
    event_id: UUID | None
    is_idempotent_replay: bool


@router.patch(
    "/{telegram_user_id}/age-status",
    response_model=UserAgeStatusResponse,
)
async def update_user_age_status(
    telegram_user_id: Annotated[int, Path(gt=0)],
    payload: UpdateUserAgeStatusRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> UserAgeStatusResponse:
    try:
        admin = await upsert_admin_user(session=db_session, payload=payload.admin)
        decision = await decide_user_age_verification(
            session=db_session,
            telegram_user_id=telegram_user_id,
            status=payload.status,
            actor_user_id=admin.id,
            reason_code=payload.reason_code,
            now=datetime.now(UTC),
        )
        if decision is None:
            await db_session.rollback()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found",
            )

        await db_session.commit()
    except AgeVerificationStatusError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Age verification data is invalid",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return UserAgeStatusResponse(
        telegram_user_id=decision.user.telegram_user_id,
        age_status=decision.user.age_status,
        event_id=decision.event.id if decision.event is not None else None,
        is_idempotent_replay=decision.is_idempotent_replay,
    )


async def upsert_admin_user(
    session: AsyncSession,
    payload: AdminActorRequest,
) -> User:
    return await upsert_telegram_user(
        session=session,
        telegram_user_id=payload.telegram_user_id,
        telegram_username=payload.telegram_username,
        first_name=payload.first_name,
        last_name=payload.last_name,
        language_code=payload.language_code,
    )
