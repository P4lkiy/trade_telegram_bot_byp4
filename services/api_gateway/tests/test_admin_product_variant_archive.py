from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from app.api import admin_products as admin_products_api
from app.api import dependencies
from app.db.session import get_db_session
from app.main import app

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"

VARIANT_ID = UUID("00000000-0000-0000-0000-000000000601")

client = TestClient(app)


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


@pytest.fixture
def fake_variant_archive(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    db_session = FakeDbSession()
    archive_variant = AsyncMock(
        return_value=SimpleNamespace(id=VARIANT_ID),
    )

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )
    monkeypatch.setattr(
        admin_products_api,
        "archive_product_variant",
        archive_variant,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, archive_variant
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def test_archive_variant_requires_internal_secret() -> None:
    response = client.delete(
        f"/internal/admin/products/variants/{VARIANT_ID}",
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_archive_variant_commits_and_returns_no_content(
    fake_variant_archive: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, archive_variant = fake_variant_archive

    response = client.delete(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 204
    assert response.content == b""
    archive_variant.assert_awaited_once_with(
        session=db_session,
        product_variant_id=VARIANT_ID,
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_archive_missing_variant_returns_404(
    fake_variant_archive: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, archive_variant = fake_variant_archive
    archive_variant.return_value = None

    response = client.delete(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Product variant not found",
    }
    db_session.commit.assert_not_awaited()


def test_archive_variant_database_failure_returns_503(
    fake_variant_archive: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, archive_variant = fake_variant_archive
    archive_variant.side_effect = SQLAlchemyError(
        "Database unavailable",
    )

    response = client.delete(
        f"/internal/admin/products/variants/{VARIANT_ID}",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Service temporarily unavailable",
    }
    db_session.commit.assert_not_awaited()
    db_session.rollback.assert_awaited_once_with()
