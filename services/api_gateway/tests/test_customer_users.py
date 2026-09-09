from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import customer_users as customer_users_api
from app.api import dependencies
from app.db.models.user import PreferredLanguage
from app.db.session import get_db_session
from app.main import app


TEST_INTERNAL_API_SECRET = "test-customer-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Customer-Bot-Internal-Secret"

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


@pytest.fixture
def fake_customer_user_update(monkeypatch: pytest.MonkeyPatch):
    db_session = FakeDbSession()
    user = SimpleNamespace(
        telegram_user_id=123,
        preferred_language=PreferredLanguage.EN,
    )
    upsert = AsyncMock()
    set_language = AsyncMock(return_value=user)

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        dependencies.settings,
        "customer_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )
    monkeypatch.setattr(customer_users_api, "upsert_telegram_user", upsert)
    monkeypatch.setattr(
        customer_users_api,
        "set_user_preferred_language",
        set_language,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, upsert, set_language
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_customer_bot_saves_language_for_telegram_user(
    fake_customer_user_update,
) -> None:
    db_session, upsert, set_language = fake_customer_user_update

    response = client.put(
        "/internal/customer/users/preferred-language",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={
            "telegram_user_id": 123,
            "telegram_username": "mark",
            "first_name": "Mark",
            "last_name": None,
            "language_code": "en",
            "preferred_language": "en",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "telegram_user_id": 123,
        "preferred_language": "en",
    }
    upsert.assert_awaited_once_with(
        session=db_session,
        telegram_user_id=123,
        telegram_username="mark",
        first_name="Mark",
        last_name=None,
        language_code="en",
    )
    set_language.assert_awaited_once_with(
        session=db_session,
        telegram_user_id=123,
        preferred_language=PreferredLanguage.EN,
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_customer_bot_language_endpoint_rejects_missing_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        dependencies.settings,
        "customer_bot_internal_api_secret",
        None,
    )

    response = client.put(
        "/internal/customer/users/preferred-language",
        json={
            "telegram_user_id": 123,
            "first_name": "Mark",
            "preferred_language": "en",
        },
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Customer Bot internal authentication is not configured",
    }
