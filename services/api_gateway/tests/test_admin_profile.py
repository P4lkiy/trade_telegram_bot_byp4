from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.api import admin_profile as profile_api
from app.api.dependencies import require_admin_bot_internal_auth
from app.db.session import get_db_session
from app.main import app


def admin_payload(telegram_user_id: int = 123) -> dict[str, object]:
    return {
        "admin": {
            "telegram_user_id": telegram_user_id,
            "telegram_username": "mark_admin",
            "first_name": "Mark",
            "last_name": None,
            "language_code": "ru",
        }
    }


def test_profile_requires_internal_auth() -> None:
    response = TestClient(app).post("/internal/admin/profile", json=admin_payload())
    assert response.status_code == 401


def test_admin_can_toggle_separate_notification_preference(monkeypatch) -> None:
    fake_user = SimpleNamespace(
        telegram_user_id=123,
        telegram_username="mark_admin",
        first_name="Mark",
        last_name=None,
        admin_order_notifications_enabled=True,
    )
    upsert = AsyncMock(return_value=fake_user)
    fake_session = SimpleNamespace(commit=AsyncMock(), rollback=AsyncMock())
    monkeypatch.setattr(profile_api, "upsert_telegram_user", upsert)
    monkeypatch.setattr(profile_api.settings, "admin_telegram_user_ids", frozenset({123}))
    app.dependency_overrides[require_admin_bot_internal_auth] = lambda: None
    app.dependency_overrides[get_db_session] = lambda: fake_session
    try:
        client = TestClient(app)
        profile = client.post("/internal/admin/profile", json=admin_payload())
        updated = client.patch(
            "/internal/admin/profile/notifications",
            json={**admin_payload(), "enabled": False},
        )
        denied = client.post("/internal/admin/profile", json=admin_payload(456))
    finally:
        app.dependency_overrides.clear()

    assert profile.status_code == 200
    assert updated.status_code == 200
    assert updated.json()["admin_order_notifications_enabled"] is False
    assert denied.status_code == 403
    assert fake_user.admin_order_notifications_enabled is False
    assert fake_session.commit.await_count == 2
