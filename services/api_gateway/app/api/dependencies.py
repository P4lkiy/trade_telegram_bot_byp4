from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.security.session import (
    MiniAppSession,
    MiniAppSessionError,
    validate_miniapp_session_token,
)

bearer_scheme = HTTPBearer(auto_error=False)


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
