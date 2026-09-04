from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api import me as me_api
from app.core.config import settings
from app.db.models.user import AccessStatus, AgeStatus
from app.db.session import get_db_session
from app.main import app
from app.security.session import create_miniapp_session_token

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.rollback = AsyncMock()


@pytest.fixture
def fake_current_user(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    db_session = FakeDbSession()
    get_user = AsyncMock(
        return_value=SimpleNamespace(
            telegram_user_id=123,
            access_status=AccessStatus.NO_ACCESS,
            age_status=AgeStatus.PENDING,
        ),
    )

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        me_api,
        "get_user_by_telegram_user_id",
        get_user,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, get_user
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def build_session_token(telegram_user_id: int = 123) -> str:
    return create_miniapp_session_token(
        telegram_user_id=telegram_user_id,
        secret=settings.miniapp_session_secret,
        ttl_seconds=settings.miniapp_session_ttl_seconds,
    )


def test_me_returns_current_user_from_database(
    fake_current_user: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, get_user = fake_current_user

    response = client.get(
        "/me",
        headers={"Authorization": f"Bearer {build_session_token()}"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "telegram_user_id": 123,
        "access_status": "no_access",
        "age_status": "pending",
    }
    get_user.assert_awaited_once_with(
        session=db_session,
        telegram_user_id=123,
    )
    db_session.rollback.assert_not_awaited()


def test_me_requires_session_token() -> None:
    response = client.get("/me")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}
    assert response.headers["www-authenticate"] == "Bearer"


def test_me_rejects_invalid_session_token() -> None:
    response = client.get(
        "/me",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_me_rejects_session_without_database_user(
    fake_current_user: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, get_user = fake_current_user
    get_user.return_value = None

    response = client.get(
        "/me",
        headers={"Authorization": f"Bearer {build_session_token()}"},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}
    assert response.headers["www-authenticate"] == "Bearer"
    get_user.assert_awaited_once_with(
        session=db_session,
        telegram_user_id=123,
    )
    db_session.rollback.assert_not_awaited()


def test_me_returns_503_when_database_fails(
    fake_current_user: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, get_user = fake_current_user
    get_user.side_effect = SQLAlchemyError("Database unavailable")

    response = client.get(
        "/me",
        headers={"Authorization": f"Bearer {build_session_token()}"},
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Service temporarily unavailable",
    }
    get_user.assert_awaited_once_with(
        session=db_session,
        telegram_user_id=123,
    )
    db_session.rollback.assert_awaited_once_with()
