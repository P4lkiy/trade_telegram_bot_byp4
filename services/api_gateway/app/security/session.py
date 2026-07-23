import time
from dataclasses import dataclass

import jwt
from jwt import InvalidTokenError


SESSION_ALGORITHM = "HS256"
SESSION_AUDIENCE = "markjanebot-miniapp"
SESSION_ISSUER = "markjanebot-api"


class MiniAppSessionError(ValueError):
    pass


@dataclass(frozen=True)
class MiniAppSession:
    telegram_user_id: int


def create_miniapp_session_token(
    telegram_user_id: int,
    secret: str,
    ttl_seconds: int,
    now: int | None = None,
) -> str:
    if telegram_user_id <= 0:
        raise ValueError("telegram_user_id must be positive")

    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive")

    current_time = int(time.time()) if now is None else now

    payload = {
        "sub": str(telegram_user_id),
        "iat": current_time,
        "exp": current_time + ttl_seconds,
        "iss": SESSION_ISSUER,
        "aud": SESSION_AUDIENCE,
    }

    return jwt.encode(payload, secret, algorithm=SESSION_ALGORITHM)


def validate_miniapp_session_token(
    token: str,
    secret: str,
    now: int | None = None,
) -> MiniAppSession:
    if not token:
        raise MiniAppSessionError("Missing Mini App session token")

    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[SESSION_ALGORITHM],
            audience=SESSION_AUDIENCE,
            issuer=SESSION_ISSUER,
            options={"verify_exp": False},
        )
    except InvalidTokenError as error:
        raise MiniAppSessionError("Invalid Mini App session token") from error

    exp = payload.get("exp")

    if isinstance(exp, bool) or not isinstance(exp, int):
        raise MiniAppSessionError("Invalid Mini App session expiration")

    current_time = int(time.time()) if now is None else now

    if exp <= current_time:
        raise MiniAppSessionError("Mini App session has expired")

    subject = payload.get("sub")

    if not isinstance(subject, str):
        raise MiniAppSessionError("Invalid Mini App session subject")

    try:
        telegram_user_id = int(subject)
    except ValueError as error:
        raise MiniAppSessionError("Invalid Mini App session subject") from error

    if telegram_user_id <= 0:
        raise MiniAppSessionError("Invalid Mini App session subject")

    return MiniAppSession(telegram_user_id=telegram_user_id)
