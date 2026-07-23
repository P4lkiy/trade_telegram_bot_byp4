import jwt
import pytest

from app.security.session import (
    SESSION_ALGORITHM,
    SESSION_AUDIENCE,
    MiniAppSessionError,
    create_miniapp_session_token,
    validate_miniapp_session_token,
)


SECRET = "a" * 64
NOW = 1_700_000_000


def test_create_and_validate_miniapp_session_token() -> None:
    token = create_miniapp_session_token(
        telegram_user_id=123,
        secret=SECRET,
        ttl_seconds=900,
        now=NOW,
    )

    session = validate_miniapp_session_token(
        token=token,
        secret=SECRET,
        now=NOW,
    )

    assert session.telegram_user_id == 123


def test_validate_miniapp_session_token_rejects_wrong_secret() -> None:
    token = create_miniapp_session_token(
        telegram_user_id=123,
        secret=SECRET,
        ttl_seconds=900,
        now=NOW,
    )

    with pytest.raises(MiniAppSessionError, match="Invalid Mini App session token"):
        validate_miniapp_session_token(
            token=token,
            secret="b" * 64,
            now=NOW,
        )


def test_validate_miniapp_session_token_rejects_expired_token() -> None:
    token = create_miniapp_session_token(
        telegram_user_id=123,
        secret=SECRET,
        ttl_seconds=1,
        now=NOW,
    )

    with pytest.raises(MiniAppSessionError, match="has expired"):
        validate_miniapp_session_token(
            token=token,
            secret=SECRET,
            now=NOW + 1,
        )


def test_validate_miniapp_session_token_rejects_wrong_issuer() -> None:
    token = jwt.encode(
        {
            "sub": "123",
            "iat": NOW,
            "exp": NOW + 900,
            "iss": "other-service",
            "aud": SESSION_AUDIENCE,
        },
        SECRET,
        algorithm=SESSION_ALGORITHM,
    )

    with pytest.raises(MiniAppSessionError, match="Invalid Mini App session token"):
        validate_miniapp_session_token(
            token=token,
            secret=SECRET,
            now=NOW,
        )
