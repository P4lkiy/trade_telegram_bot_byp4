from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from app.api import admin_users as admin_users_api
from app.api import dependencies
from app.db.models.user import AgeStatus
from app.db.session import get_db_session
from app.main import app

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"
TARGET_TELEGRAM_USER_ID = 456

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_age_status_payload(
    *,
    age_status: str = "verified",
    reason_code: str | None = "manual_check",
) -> dict[str, object]:
    return {
        "admin": {
            "telegram_user_id": 123,
            "telegram_username": "mark_admin",
            "first_name": "Mark",
            "last_name": None,
            "language_code": "ru",
        },
        "status": age_status,
        "reason_code": reason_code,
    }


@pytest.fixture
def fake_age_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock]:
    db_session = FakeDbSession()
    admin_id = UUID("00000000-0000-0000-0000-000000000001")
    event_id = UUID("00000000-0000-0000-0000-000000000002")
    upsert_admin = AsyncMock(return_value=SimpleNamespace(id=admin_id))
    decide = AsyncMock(
        return_value=SimpleNamespace(
            user=SimpleNamespace(
                telegram_user_id=TARGET_TELEGRAM_USER_ID,
                age_status=AgeStatus.VERIFIED,
            ),
            event=SimpleNamespace(id=event_id),
            is_idempotent_replay=False,
        ),
    )

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )
    monkeypatch.setattr(admin_users_api, "upsert_admin_user", upsert_admin)
    monkeypatch.setattr(
        admin_users_api,
        "decide_user_age_verification",
        decide,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, upsert_admin, decide
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_update_age_status_requires_internal_admin_secret(
    fake_age_verification: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    _, upsert_admin, decide = fake_age_verification

    response = client.patch(
        f"/internal/admin/users/{TARGET_TELEGRAM_USER_ID}/age-status",
        json=build_age_status_payload(),
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}
    upsert_admin.assert_not_awaited()
    decide.assert_not_awaited()


def test_update_age_status_commits_decision(
    fake_age_verification: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    db_session, upsert_admin, decide = fake_age_verification

    response = client.patch(
        f"/internal/admin/users/{TARGET_TELEGRAM_USER_ID}/age-status",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_age_status_payload(),
    )

    assert response.status_code == 200
    assert response.json() == {
        "telegram_user_id": TARGET_TELEGRAM_USER_ID,
        "age_status": "verified",
        "event_id": "00000000-0000-0000-0000-000000000002",
        "is_idempotent_replay": False,
    }
    upsert_admin.assert_awaited_once()
    admin_call = upsert_admin.await_args.kwargs
    assert admin_call["session"] is db_session
    assert admin_call["payload"].telegram_user_id == 123
    assert admin_call["payload"].telegram_username == "mark_admin"
    decide.assert_awaited_once()
    decision_call = decide.await_args.kwargs
    assert decision_call["session"] is db_session
    assert decision_call["telegram_user_id"] == TARGET_TELEGRAM_USER_ID
    assert decision_call["status"] is AgeStatus.VERIFIED
    assert decision_call["actor_user_id"] == UUID(
        "00000000-0000-0000-0000-000000000001",
    )
    assert decision_call["reason_code"] == "manual_check"
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_update_age_status_rejects_pending_and_missing_rejection_reason(
    fake_age_verification: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    _, upsert_admin, decide = fake_age_verification

    pending_response = client.patch(
        f"/internal/admin/users/{TARGET_TELEGRAM_USER_ID}/age-status",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_age_status_payload(age_status="pending"),
    )
    rejected_response = client.patch(
        f"/internal/admin/users/{TARGET_TELEGRAM_USER_ID}/age-status",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_age_status_payload(age_status="rejected", reason_code=None),
    )

    assert pending_response.status_code == 422
    assert rejected_response.status_code == 422
    upsert_admin.assert_not_awaited()
    decide.assert_not_awaited()


def test_update_age_status_rolls_back_for_missing_user(
    fake_age_verification: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    db_session, _, decide = fake_age_verification
    decide.return_value = None

    response = client.patch(
        f"/internal/admin/users/{TARGET_TELEGRAM_USER_ID}/age-status",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_age_status_payload(),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "User not found"}
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()


def test_update_age_status_rolls_back_database_failure(
    fake_age_verification: tuple[FakeDbSession, AsyncMock, AsyncMock],
) -> None:
    db_session, _, decide = fake_age_verification
    decide.side_effect = SQLAlchemyError("Database unavailable")

    response = client.patch(
        f"/internal/admin/users/{TARGET_TELEGRAM_USER_ID}/age-status",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_age_status_payload(),
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()
