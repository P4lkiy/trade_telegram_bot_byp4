import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

from fastapi.testclient import TestClient

from app.api import admin_access_codes as codes_api
from app.api.dependencies import require_admin_bot_internal_auth
from app.db.models.access_code import AccessCodeStatus
from app.db.session import get_db_session
from app.main import app
from app.security.access_code_crypto import calculate_access_code_digest
from app.services.admin_access_code_browser import (
    AccessCodePage,
    AccessCodeRecord,
    list_admin_access_codes,
)

CODE_ID = UUID("00000000-0000-0000-0000-000000000044")
NOW = datetime(2030, 1, 1, tzinfo=UTC)


def test_code_history_and_lookup_require_internal_auth() -> None:
    client = TestClient(app)
    assert client.get("/internal/admin/access-codes").status_code == 401
    assert client.post(
        "/internal/admin/access-codes/lookup", json={"query": str(CODE_ID)}
    ).status_code == 401


def test_code_history_never_returns_raw_code_or_digest(monkeypatch) -> None:
    record = AccessCodeRecord(
        code=SimpleNamespace(
            id=CODE_ID,
            status=AccessCodeStatus.REDEEMED,
            created_at=NOW,
            expires_at=NOW,
            redeemed_at=NOW,
            revoked_at=None,
            code_digest="sensitive-digest",
        ),
        redeemed_by_telegram_user_id=123,
    )
    list_codes = AsyncMock(return_value=AccessCodePage(items=(record,), has_more=False))
    find_code = AsyncMock(return_value=record)
    monkeypatch.setattr(codes_api, "list_admin_access_codes", list_codes)
    monkeypatch.setattr(codes_api, "find_admin_access_code", find_code)
    fake_session = object()
    app.dependency_overrides[require_admin_bot_internal_auth] = lambda: None
    app.dependency_overrides[get_db_session] = lambda: fake_session
    try:
        client = TestClient(app)
        history = client.get("/internal/admin/access-codes")
        lookup = client.post(
            "/internal/admin/access-codes/lookup", json={"query": str(CODE_ID)}
        )
    finally:
        app.dependency_overrides.clear()

    assert history.status_code == 200
    assert lookup.status_code == 200
    for response in (history, lookup):
        assert response.headers["cache-control"] == "no-store"
        assert "sensitive-digest" not in response.text
        assert "access_code" not in response.json()
    find_code.assert_awaited_once_with(
        fake_session,
        code_id=CODE_ID,
        code_digest=None,
    )


def test_code_history_limits_page() -> None:
    async def scenario() -> None:
        code = SimpleNamespace(id=CODE_ID)
        session = SimpleNamespace(
            execute=AsyncMock(
                return_value=SimpleNamespace(all=lambda: [(code, None)] * 11)
            )
        )
        page = await list_admin_access_codes(session, limit=10)
        assert len(page.items) == 10
        assert page.has_more is True

    asyncio.run(scenario())


def test_lookup_by_raw_code_hashes_before_query(monkeypatch) -> None:
    lookup = AsyncMock(return_value=None)
    monkeypatch.setattr(codes_api, "find_admin_access_code", lookup)
    fake_session = object()
    app.dependency_overrides[require_admin_bot_internal_auth] = lambda: None
    app.dependency_overrides[get_db_session] = lambda: fake_session
    try:
        response = TestClient(app).post(
            "/internal/admin/access-codes/lookup",
            json={"query": "ABCD-EFGH-JKLM-NPQR-STUV"},
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 404
    lookup.assert_awaited_once_with(
        fake_session,
        code_id=None,
        code_digest=calculate_access_code_digest(
            access_code="ABCD-EFGH-JKLM-NPQR-STUV",
            secret=codes_api.settings.access_code_hmac_secret,
        ),
    )
