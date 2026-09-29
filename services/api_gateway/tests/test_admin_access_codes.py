from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from app.api import admin_access_codes as admin_access_codes_api
from app.api import dependencies
from app.core.config import settings
from app.db.models.access_code import AccessCodeStatus
from app.db.session import get_db_session
from app.main import app
from app.services.access_codes import AccessCodeRevocationUnavailableError

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_create_access_code_payload() -> dict[str, object]:
    return {
        "request_id": "00000000-0000-0000-0000-000000000002",
        "admin": {
            "telegram_user_id": 123,
            "telegram_username": "mark_admin",
            "first_name": "Mark",
            "last_name": None,
            "language_code": "ru",
        },
        "expires_in_days": 7,
    }


@pytest.fixture
def fake_access_code_creation(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock, datetime]:
    db_session = FakeDbSession()
    admin_id = UUID("00000000-0000-0000-0000-000000000001")
    code_id = UUID("00000000-0000-0000-0000-000000000002")
    expires_at = datetime(2030, 1, 8, tzinfo=UTC)

    upsert_admin = AsyncMock(
        return_value=SimpleNamespace(id=admin_id),
    )
    create_code = AsyncMock(
        return_value=SimpleNamespace(
            access_code=SimpleNamespace(
                id=code_id,
                status=AccessCodeStatus.ACTIVE,
                expires_at=expires_at,
            ),
            raw_code="ABCD-EFGH-JKLM-NPQR-STUV",
        ),
    )

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )
    monkeypatch.setattr(
        admin_access_codes_api,
        "upsert_telegram_user",
        upsert_admin,
    )
    monkeypatch.setattr(
        admin_access_codes_api,
        "create_access_code_idempotent",
        create_code,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, upsert_admin, create_code, expires_at
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_create_access_code_requires_internal_admin_secret(
    fake_access_code_creation: tuple[FakeDbSession, AsyncMock, AsyncMock, datetime],
) -> None:
    _, upsert_admin, create_code, _ = fake_access_code_creation

    response = client.post(
        "/internal/admin/access-codes",
        json=build_create_access_code_payload(),
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}
    upsert_admin.assert_not_awaited()
    create_code.assert_not_awaited()


def test_create_access_code_commits_and_returns_raw_code(
    fake_access_code_creation: tuple[FakeDbSession, AsyncMock, AsyncMock, datetime],
) -> None:
    db_session, upsert_admin, create_code, expected_expires_at = (
        fake_access_code_creation
    )
    before_request = datetime.now(UTC)

    response = client.post(
        "/internal/admin/access-codes",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_create_access_code_payload(),
    )

    after_request = datetime.now(UTC)

    assert response.status_code == 201
    assert response.json()["id"] == "00000000-0000-0000-0000-000000000002"
    assert response.json()["access_code"] == "ABCD-EFGH-JKLM-NPQR-STUV"
    assert response.json()["status"] == "active"
    assert (
        datetime.fromisoformat(
            response.json()["expires_at"].replace("Z", "+00:00"),
        )
        == expected_expires_at
    )

    upsert_admin.assert_awaited_once_with(
        session=db_session,
        telegram_user_id=123,
        telegram_username="mark_admin",
        first_name="Mark",
        last_name=None,
        language_code="ru",
    )

    create_call = create_code.await_args.kwargs
    assert create_call["session"] is db_session
    assert create_call["request_id"] == UUID("00000000-0000-0000-0000-000000000002")
    assert create_call["created_by_user_id"] == UUID(
        "00000000-0000-0000-0000-000000000001",
    )
    assert create_call["hmac_secret"] == settings.access_code_hmac_secret
    assert before_request + timedelta(days=7) <= create_call["expires_at"]
    assert create_call["expires_at"] <= after_request + timedelta(days=7)

    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_create_access_code_rejects_invalid_expiry(
    fake_access_code_creation: tuple[FakeDbSession, AsyncMock, AsyncMock, datetime],
) -> None:
    _, upsert_admin, create_code, _ = fake_access_code_creation
    payload = build_create_access_code_payload()
    payload["expires_in_days"] = 0

    response = client.post(
        "/internal/admin/access-codes",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=payload,
    )

    assert response.status_code == 422
    upsert_admin.assert_not_awaited()
    create_code.assert_not_awaited()


def test_create_access_code_rolls_back_database_failure(
    fake_access_code_creation: tuple[FakeDbSession, AsyncMock, AsyncMock, datetime],
) -> None:
    db_session, _, create_code, _ = fake_access_code_creation
    create_code.side_effect = SQLAlchemyError("Database unavailable")

    response = client.post(
        "/internal/admin/access-codes",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json=build_create_access_code_payload(),
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()


def test_revoke_code_commits_and_records_admin(
    fake_access_code_creation: tuple[FakeDbSession, AsyncMock, AsyncMock, datetime],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_session, upsert_admin, _, expires_at = fake_access_code_creation
    code_id = UUID("00000000-0000-0000-0000-000000000002")
    revoke_code = AsyncMock(
        return_value=SimpleNamespace(
            id=code_id,
            status=AccessCodeStatus.REVOKED,
            created_at=datetime(2030, 1, 1, tzinfo=UTC),
            expires_at=expires_at,
            redeemed_at=None,
            revoked_at=datetime(2030, 1, 2, tzinfo=UTC),
        )
    )
    monkeypatch.setattr(admin_access_codes_api, "revoke_access_code", revoke_code)

    response = client.post(
        f"/internal/admin/access-codes/{code_id}/revoke",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={"admin": build_create_access_code_payload()["admin"]},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "revoked"
    assert response.headers["Cache-Control"] == "no-store"
    assert (
        revoke_code.await_args.kwargs["revoked_by_user_id"]
        == upsert_admin.return_value.id
    )
    db_session.commit.assert_awaited_once_with()


def test_revoke_redeemed_code_returns_conflict(
    fake_access_code_creation: tuple[FakeDbSession, AsyncMock, AsyncMock, datetime],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_session, _, _, _ = fake_access_code_creation
    revoke_code = AsyncMock(side_effect=AccessCodeRevocationUnavailableError())
    monkeypatch.setattr(admin_access_codes_api, "revoke_access_code", revoke_code)

    response = client.post(
        "/internal/admin/access-codes/00000000-0000-0000-0000-000000000002/revoke",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
        json={"admin": build_create_access_code_payload()["admin"]},
    )

    assert response.status_code == 409
    db_session.rollback.assert_awaited_once_with()
    db_session.commit.assert_not_awaited()
