import hmac
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import (
    APIKeyHeader,
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.user import AccessStatus, AgeStatus, User
from app.db.session import get_db_session
from app.security.session import (
    MiniAppSession,
    MiniAppSessionError,
    validate_miniapp_session_token,
)
from app.security.admin_request import verify_admin_request
from app.services.users import get_user_by_telegram_user_id

bearer_scheme = HTTPBearer(auto_error=False)
admin_bot_internal_secret_scheme = APIKeyHeader(
    name="X-Admin-Bot-Internal-Secret",
    scheme_name="AdminBotInternalSecret",
    auto_error=False,
)
customer_bot_internal_secret_scheme = APIKeyHeader(
    name="X-Customer-Bot-Internal-Secret",
    scheme_name="CustomerBotInternalSecret",
    auto_error=False,
)


def get_current_miniapp_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> MiniAppSession:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return validate_miniapp_session_token(
            token=credentials.credentials,
            secret=settings.miniapp_session_secret,
        )
    except MiniAppSessionError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error


async def get_current_activated_user(
    miniapp_session: Annotated[
        MiniAppSession,
        Depends(get_current_miniapp_session),
    ],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> User:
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

    if user.access_status is not AccessStatus.CODE_ACTIVATED or (
        settings.age_verification_enabled and user.age_status is not AgeStatus.VERIFIED
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied",
        )

    return user


async def require_admin_bot_internal_auth(
    request: Request,
    provided_secret: str | None = Depends(admin_bot_internal_secret_scheme),
) -> None:
    expected_secret = settings.admin_bot_internal_api_secret.get_secret_value()

    if provided_secret is None or not hmac.compare_digest(
        provided_secret,
        expected_secret,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    await verify_admin_request(request)


def require_customer_bot_internal_auth(
    provided_secret: str | None = Depends(customer_bot_internal_secret_scheme),
) -> None:
    configured_secret = settings.customer_bot_internal_api_secret
    if configured_secret is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Customer Bot internal authentication is not configured",
        )

    expected_secret = configured_secret.get_secret_value()
    if provided_secret is None or not hmac.compare_digest(
        provided_secret,
        expected_secret,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
