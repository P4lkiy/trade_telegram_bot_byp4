import hmac

from fastapi import Depends, HTTPException, status
from fastapi.security import (
    APIKeyHeader,
    HTTPAuthorizationCredentials,
    HTTPBearer,
)

from app.core.config import settings
from app.security.session import (
    MiniAppSession,
    MiniAppSessionError,
    validate_miniapp_session_token,
)

bearer_scheme = HTTPBearer(auto_error=False)
admin_bot_internal_secret_scheme = APIKeyHeader(
    name="X-Admin-Bot-Internal-Secret",
    scheme_name="AdminBotInternalSecret",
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


def require_admin_bot_internal_auth(
    provided_secret: str | None = Depends(admin_bot_internal_secret_scheme),
) -> None:
    expected_secret = settings.admin_bot_internal_api_secret.get_secret_value()

    if provided_secret is None or not hmac.compare_digest(
        provided_secret, expected_secret
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
