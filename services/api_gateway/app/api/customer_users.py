from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_customer_bot_internal_auth
from app.db.models.user import PreferredLanguage
from app.db.session import get_db_session
from app.services.users import set_user_preferred_language, upsert_telegram_user

router = APIRouter(
    prefix="/internal/customer/users",
    tags=["internal-customer-users"],
    dependencies=[Depends(require_customer_bot_internal_auth)],
)


class SetCustomerLanguageRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    telegram_user_id: int = Field(gt=0)
    telegram_username: str | None = Field(default=None, max_length=64)
    first_name: str = Field(min_length=1, max_length=128)
    last_name: str | None = Field(default=None, max_length=128)
    language_code: str | None = Field(default=None, max_length=16)
    preferred_language: PreferredLanguage


class CustomerLanguageResponse(BaseModel):
    telegram_user_id: int
    preferred_language: PreferredLanguage


@router.put("/preferred-language", response_model=CustomerLanguageResponse)
async def set_customer_preferred_language(
    payload: SetCustomerLanguageRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CustomerLanguageResponse:
    try:
        await upsert_telegram_user(
            session=db_session,
            telegram_user_id=payload.telegram_user_id,
            telegram_username=payload.telegram_username,
            first_name=payload.first_name,
            last_name=payload.last_name,
            language_code=payload.language_code,
        )
        user = await set_user_preferred_language(
            session=db_session,
            telegram_user_id=payload.telegram_user_id,
            preferred_language=payload.preferred_language,
        )
        if user is None:
            await db_session.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="User language could not be saved",
            )

        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return CustomerLanguageResponse(
        telegram_user_id=user.telegram_user_id,
        preferred_language=user.preferred_language,
    )
