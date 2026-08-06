import json
import time
from urllib.parse import urlencode
from unittest.mock import AsyncMock
import pytest

from app.api import auth as auth_api
from app.db.session import get_db_session
from fastapi.testclient import TestClient
from app.security.session import validate_miniapp_session_token
from sqlalchemy.exc import SQLAlchemyError
from app.core.config import settings
from app.main import app
from app.security.telegram_init_data import (
    build_data_check_string,
    calculate_init_data_hash,
)


client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


@pytest.fixture
def fake_db_session(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    db_session = FakeDbSession()
    upsert = AsyncMock()

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(auth_api, "upsert_telegram_user", upsert)
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, upsert
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def build_valid_init_data() -> str:
    data = {
        "auth_date": str(int(time.time())),
        "query_id": "query-1",
        "user": json.dumps(
            {
                "id": 123,
                "first_name": "Mark",
                "username": "mark",
            },
            separators=(",", ":"),
        ),
    }
    data["hash"] = calculate_init_data_hash(
        data_check_string=build_data_check_string(data),
        bot_token=settings.customer_bot_token,
    )

    return urlencode(data)


def test_authenticate_telegram_miniapp_accepts_valid_init_data(
    fake_db_session: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, upsert = fake_db_session
    response = client.post(
        "/auth/telegram-miniapp",
        json={"init_data": build_valid_init_data()},
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["telegram_user_id"] == 123
    assert payload["first_name"] == "Mark"
    assert payload["username"] == "mark"
    assert payload["expires_in_seconds"] == settings.miniapp_session_ttl_seconds

    session = validate_miniapp_session_token(
        token=payload["session_token"],
        secret=settings.miniapp_session_secret,
    )

    assert session.telegram_user_id == 123
    upsert.assert_awaited_once_with(
        session=db_session,
        telegram_user_id=123,
        telegram_username="mark",
        first_name="Mark",
        last_name=None,
        language_code=None,
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_authenticate_telegram_miniapp_rejects_tampered_init_data() -> None:
    tampered_init_data = build_valid_init_data().replace(
        "query_id=query-1",
        "query_id=query-2",
    )

    response = client.post(
        "/auth/telegram-miniapp",
        json={"init_data": tampered_init_data},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid Telegram Mini App data"}


def test_authenticate_telegram_miniapp_requires_init_data() -> None:
    response = client.post("/auth/telegram-miniapp", json={})

    assert response.status_code == 422


def test_authenticate_telegram_miniapp_returns_503_when_user_upsert_fails(
    fake_db_session: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, upsert = fake_db_session
    upsert.side_effect = SQLAlchemyError("Database unavailable")

    response = client.post(
        "/auth/telegram-miniapp",
        json={"init_data": build_valid_init_data()},
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    upsert.assert_awaited_once()
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()
