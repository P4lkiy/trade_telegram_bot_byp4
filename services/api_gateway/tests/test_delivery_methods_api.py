from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api import admin_delivery_methods as admin_delivery_methods_api
from app.api import delivery_methods as delivery_methods_api
from app.api import dependencies
from app.api.dependencies import get_current_activated_user
from app.db.models.delivery import DeliveryMethodKind
from app.db.session import get_db_session
from app.main import app
from app.services.delivery_methods import DeliveryMethodUpdate, NewDeliveryMethod

client = TestClient(app)

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"
METHOD_ID = UUID("00000000-0000-0000-0000-000000000080")


class FakeDbSession:
    def __init__(self) -> None:
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


def build_delivery_method(
    *,
    is_active: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=METHOD_ID,
        code="pickup-store",
        kind=DeliveryMethodKind.PICKUP,
        title="Store pickup",
        description="Collect from the store",
        price_amount=0,
        currency="EUR",
        sort_order=1,
        is_active=is_active,
    )


@pytest.fixture
def fake_public_delivery_methods_api(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock]:
    db_session = FakeDbSession()
    list_methods = AsyncMock(return_value=(build_delivery_method(),))

    async def override_get_current_activated_user():
        return SimpleNamespace(id=UUID("00000000-0000-0000-0000-000000000010"))

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        delivery_methods_api,
        "list_active_delivery_methods",
        list_methods,
    )
    app.dependency_overrides[get_current_activated_user] = (
        override_get_current_activated_user
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield db_session, list_methods
    finally:
        app.dependency_overrides.pop(get_current_activated_user, None)
        app.dependency_overrides.pop(get_db_session, None)


@pytest.fixture
def fake_admin_delivery_methods_api(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeDbSession, AsyncMock, AsyncMock, AsyncMock, AsyncMock, AsyncMock]:
    db_session = FakeDbSession()
    list_methods = AsyncMock(return_value=(build_delivery_method(),))
    get_method = AsyncMock(return_value=build_delivery_method())
    create_method = AsyncMock(return_value=build_delivery_method())
    update_method = AsyncMock(return_value=build_delivery_method())
    archive_method = AsyncMock(return_value=build_delivery_method(is_active=False))

    async def override_get_db_session():
        yield db_session

    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )
    monkeypatch.setattr(
        admin_delivery_methods_api,
        "list_admin_delivery_methods",
        list_methods,
    )
    monkeypatch.setattr(
        admin_delivery_methods_api,
        "get_delivery_method_by_id",
        get_method,
    )
    monkeypatch.setattr(
        admin_delivery_methods_api,
        "create_delivery_method",
        create_method,
    )
    monkeypatch.setattr(
        admin_delivery_methods_api,
        "update_delivery_method",
        update_method,
    )
    monkeypatch.setattr(
        admin_delivery_methods_api,
        "archive_delivery_method",
        archive_method,
    )
    app.dependency_overrides[get_db_session] = override_get_db_session

    try:
        yield (
            db_session,
            list_methods,
            get_method,
            create_method,
            update_method,
            archive_method,
        )
    finally:
        app.dependency_overrides.pop(get_db_session, None)


def admin_headers() -> dict[str, str]:
    return {INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET}


def test_public_delivery_methods_require_miniapp_session() -> None:
    response = client.get("/delivery-methods")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_public_delivery_methods_return_only_client_safe_fields(
    fake_public_delivery_methods_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    _, list_methods = fake_public_delivery_methods_api

    response = client.get("/delivery-methods")

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": str(METHOD_ID),
                "code": "pickup-store",
                "kind": "pickup",
                "title": "Store pickup",
                "description": "Collect from the store",
                "price_amount": 0,
                "currency": "EUR",
            },
        ],
    }
    assert "is_active" not in response.json()["items"][0]
    assert "sort_order" not in response.json()["items"][0]
    list_methods.assert_awaited_once()


def test_public_delivery_methods_database_failure_returns_503(
    fake_public_delivery_methods_api: tuple[FakeDbSession, AsyncMock],
) -> None:
    db_session, list_methods = fake_public_delivery_methods_api
    list_methods.side_effect = SQLAlchemyError("Database unavailable")

    response = client.get("/delivery-methods")

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    db_session.rollback.assert_awaited_once_with()


def test_admin_delivery_methods_require_internal_secret() -> None:
    response = client.get("/internal/admin/delivery-methods")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_admin_delivery_methods_list_all_methods(
    fake_admin_delivery_methods_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    _, list_methods, _, _, _, _ = fake_admin_delivery_methods_api

    response = client.get(
        "/internal/admin/delivery-methods",
        headers=admin_headers(),
        params={"limit": 10, "offset": 2},
    )

    assert response.status_code == 200
    assert response.json()["items"][0]["is_active"] is True
    assert response.json()["items"][0]["sort_order"] == 1
    list_methods.assert_awaited_once_with(
        session=ANY,
        limit=10,
        offset=2,
        is_active=None,
    )


def test_admin_delivery_methods_can_filter_archived_methods(
    fake_admin_delivery_methods_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    _, list_methods, _, _, _, _ = fake_admin_delivery_methods_api

    response = client.get(
        "/internal/admin/delivery-methods",
        headers=admin_headers(),
        params={"is_active": "false"},
    )

    assert response.status_code == 200
    list_methods.assert_awaited_once_with(
        session=ANY,
        limit=20,
        offset=0,
        is_active=False,
    )


def test_admin_delivery_method_create_commits(
    fake_admin_delivery_methods_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, _, _, create_method, _, _ = fake_admin_delivery_methods_api

    response = client.post(
        "/internal/admin/delivery-methods",
        headers=admin_headers(),
        json={
            "code": "pickup-store",
            "kind": "pickup",
            "title": "Store pickup",
            "description": "Collect from the store",
            "price_amount": 0,
            "currency": "EUR",
            "sort_order": 1,
        },
    )

    assert response.status_code == 201
    create_method.assert_awaited_once_with(
        session=db_session,
        delivery_method_data=NewDeliveryMethod(
            code="pickup-store",
            kind=DeliveryMethodKind.PICKUP,
            title="Store pickup",
            description="Collect from the store",
            price_amount=0,
            currency="EUR",
            sort_order=1,
            is_active=True,
        ),
    )
    db_session.commit.assert_awaited_once_with()
    db_session.rollback.assert_not_awaited()


def test_admin_delivery_method_rejects_duplicate_code(
    fake_admin_delivery_methods_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, _, _, create_method, _, _ = fake_admin_delivery_methods_api
    create_method.side_effect = IntegrityError("INSERT", {}, Exception("duplicate"))

    response = client.post(
        "/internal/admin/delivery-methods",
        headers=admin_headers(),
        json={
            "code": "pickup-store",
            "kind": "pickup",
            "title": "Store pickup",
        },
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "Delivery method code already exists"}
    db_session.rollback.assert_awaited_once_with()
    db_session.commit.assert_not_awaited()


def test_admin_delivery_method_update_can_clear_description(
    fake_admin_delivery_methods_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, _, _, _, update_method, _ = fake_admin_delivery_methods_api

    response = client.patch(
        f"/internal/admin/delivery-methods/{METHOD_ID}",
        headers=admin_headers(),
        json={"description": None, "price_amount": 1000},
    )

    assert response.status_code == 200
    update_method.assert_awaited_once_with(
        session=db_session,
        delivery_method_id=METHOD_ID,
        delivery_method_update=DeliveryMethodUpdate(
            description=None,
            description_is_set=True,
            price_amount=1000,
        ),
    )
    db_session.commit.assert_awaited_once_with()


def test_admin_delivery_method_update_rejects_empty_payload(
    fake_admin_delivery_methods_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, _, _, _, update_method, _ = fake_admin_delivery_methods_api

    response = client.patch(
        f"/internal/admin/delivery-methods/{METHOD_ID}",
        headers=admin_headers(),
        json={},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "At least one field must be provided"}
    update_method.assert_not_awaited()
    db_session.commit.assert_not_awaited()


def test_admin_delivery_method_rejects_price_above_database_limit(
    fake_admin_delivery_methods_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, _, _, _, update_method, _ = fake_admin_delivery_methods_api

    response = client.patch(
        f"/internal/admin/delivery-methods/{METHOD_ID}",
        headers=admin_headers(),
        json={"price_amount": 2_147_483_648},
    )

    assert response.status_code == 422
    update_method.assert_not_awaited()
    db_session.commit.assert_not_awaited()


def test_admin_delivery_method_archive_commits(
    fake_admin_delivery_methods_api: tuple[
        FakeDbSession,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
        AsyncMock,
    ],
) -> None:
    db_session, _, _, _, _, archive_method = fake_admin_delivery_methods_api

    response = client.delete(
        f"/internal/admin/delivery-methods/{METHOD_ID}",
        headers=admin_headers(),
    )

    assert response.status_code == 204
    assert response.content == b""
    archive_method.assert_awaited_once_with(
        session=db_session,
        delivery_method_id=METHOD_ID,
    )
    db_session.commit.assert_awaited_once_with()
