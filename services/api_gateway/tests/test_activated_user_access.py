from types import SimpleNamespace
from typing import Annotated
from unittest.mock import AsyncMock

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api import dependencies
from app.core.config import settings
from app.db.models.user import AccessStatus, AgeStatus, User
from app.db.session import get_db_session
from app.security.session import create_miniapp_session_token

app = FastAPI()


@app.get("/protected")
async def protected_endpoint(
    user: Annotated[
        User,
        Depends(dependencies.get_current_activated_user),
    ],
) -> dict[str, int]:
    return {"telegram_user_id": user.telegram_user_id}


client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.rollback = AsyncMock()


@pytest.fixture(autouse=True)
def enable_age_verification(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "age_verification_enabled", True)


@pytest.fixture
def fake_user_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    db_session = FakeDbSession()
    get_user = AsyncMock()

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        dependencies,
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


def test_activated_user_is_allowed(
    fake_user_lookup: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, get_user = fake_user_lookup
    get_user.return_value = SimpleNamespace(
        telegram_user_id=123,
        access_status=AccessStatus.CODE_ACTIVATED,
        age_status=AgeStatus.VERIFIED,
    )

    response = client.get(
        "/protected",
        headers={"Authorization": f"Bearer {build_session_token()}"},
    )

    assert response.status_code == 200
    assert response.json() == {"telegram_user_id": 123}
    get_user.assert_awaited_once_with(
        session=db_session,
        telegram_user_id=123,
    )
    db_session.rollback.assert_not_awaited()


def test_activated_user_is_allowed_when_age_verification_is_disabled(
    fake_user_lookup: tuple[FakeDbSession, AsyncMock],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_session, get_user = fake_user_lookup
    monkeypatch.setattr(settings, "age_verification_enabled", False)
    get_user.return_value = SimpleNamespace(
        telegram_user_id=123,
        access_status=AccessStatus.CODE_ACTIVATED,
        age_status=AgeStatus.PENDING,
    )

    response = client.get(
        "/protected",
        headers={"Authorization": f"Bearer {build_session_token()}"},
    )

    assert response.status_code == 200
    assert response.json() == {"telegram_user_id": 123}
    db_session.rollback.assert_not_awaited()


@pytest.mark.parametrize(
    ("access_status", "age_status"),
    [
        (AccessStatus.NO_ACCESS, AgeStatus.VERIFIED),
        (AccessStatus.BLOCKED, AgeStatus.VERIFIED),
        (AccessStatus.CODE_ACTIVATED, AgeStatus.PENDING),
        (AccessStatus.CODE_ACTIVATED, AgeStatus.REJECTED),
    ],
)
def test_user_without_activated_code_is_denied(
    fake_user_lookup: tuple[FakeDbSession, AsyncMock],
    access_status: AccessStatus,
    age_status: AgeStatus,
) -> None:
    _, get_user = fake_user_lookup
    get_user.return_value = SimpleNamespace(
        telegram_user_id=123,
        access_status=access_status,
        age_status=age_status,
    )

    response = client.get(
        "/protected",
        headers={"Authorization": f"Bearer {build_session_token()}"},
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Access denied"}


def test_missing_user_is_not_authenticated(
    fake_user_lookup: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, get_user = fake_user_lookup
    get_user.return_value = None

    response = client.get(
        "/protected",
        headers={"Authorization": f"Bearer {build_session_token()}"},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_database_failure_returns_503(
    fake_user_lookup: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, get_user = fake_user_lookup
    get_user.side_effect = SQLAlchemyError("Database unavailable")

    response = client.get(
        "/protected",
        headers={"Authorization": f"Bearer {build_session_token()}"},
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    db_session.rollback.assert_awaited_once_with()
