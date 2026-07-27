from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.security.session import create_miniapp_session_token

client = TestClient(app)


def build_session_token(telegram_user_id: int = 123) -> str:
    return create_miniapp_session_token(
        telegram_user_id=telegram_user_id,
        secret=settings.miniapp_session_secret,
        ttl_seconds=settings.miniapp_session_ttl_seconds,
    )


def test_me_accepts_valid_session_token() -> None:
    token = build_session_token()

    response = client.get(
        "/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {"telegram_user_id": 123}


def test_me_requires_session_token() -> None:
    response = client.get("/me")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}
    assert response.headers["www-authenticate"] == "Bearer"


def test_me_rejects_invalid_session_token() -> None:
    response = client.get(
        "/me",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}
