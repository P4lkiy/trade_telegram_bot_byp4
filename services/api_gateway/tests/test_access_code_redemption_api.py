from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from sqlalchemy.exc import SQLAlchemyError
from app.api import access_codes as access_codes_api
from app.core.config import settings
from app.db.models.user import AccessStatus, AgeStatus
from app.db.session import get_db_session
from app.main import app
from app.security.session import create_miniapp_session_token
from app.services.access_codes import AccessCodeRedemptionError

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


@pytest.fixture
def fake_redemption(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    db_session = FakeDbSession()
    redeem = AsyncMock(
        return_value=SimpleNamespace(
            user=SimpleNamespace(
                access_status=AccessStatus.CODE_ACTIVATED,
                age_status=AgeStatus.PENDING,
            ),
        ),
    )

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        access_codes_api,
        "redeem_access_code",
        redeem,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, redeem
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def build_session_token(telegram_user_id: int = 123) -> str:
    return create_miniapp_session_token(
        telegram_user_id=telegram_user_id,
        secret=settings.miniapp_session_secret,
        ttl_seconds=settings.miniapp_session_ttl_seconds,
    )


def test_redeem_access_code_uses_current_miniapp_user(
    fake_redemption: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, redeem = fake_redemption
    access_code = "ABCD-EFGH-JKLM-NPQR-STUV"

    response = client.post(
        "/access-codes/redeem",
        headers={"Authorization": f"Bearer {build_session_token()}"},
        json={"access_code": access_code},
    )

    assert response.status_code == 200
    assert response.json() == {
        "access_status": "code_activated",
        "age_status": "pending",
    }
    redeem.assert_awaited_once_with(
        session=db_session,
        access_code=access_code,
        telegram_user_id=123,
        hmac_secret=settings.access_code_hmac_secret,
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_redeem_access_code_returns_generic_error_for_unavailable_code(
    fake_redemption: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, redeem = fake_redemption
    redeem.side_effect = AccessCodeRedemptionError("Code belongs to another user")

    response = client.post(
        "/access-codes/redeem",
        headers={"Authorization": f"Bearer {build_session_token()}"},
        json={"access_code": "ABCD-EFGH-JKLM-NPQR-STUV"},
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Invalid or unavailable access code",
    }
    redeem.assert_awaited_once()
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()


def test_redeem_access_code_returns_503_when_database_fails(
    fake_redemption: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, redeem = fake_redemption
    redeem.side_effect = SQLAlchemyError("Database unavailable")

    response = client.post(
        "/access-codes/redeem",
        headers={"Authorization": f"Bearer {build_session_token()}"},
        json={"access_code": "ABCD-EFGH-JKLM-NPQR-STUV"},
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Service temporarily unavailable",
    }
    redeem.assert_awaited_once()
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()
