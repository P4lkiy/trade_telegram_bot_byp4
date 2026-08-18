from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import dependencies

TEST_INTERNAL_API_SECRET = "test-admin-bot-internal-secret-123456"
INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"

app = FastAPI()


@app.get(
    "/internal-test",
    dependencies=[Depends(dependencies.require_admin_bot_internal_auth)],
)
async def internal_test() -> dict[str, bool]:
    return {"ok": True}


client = TestClient(app)


def test_internal_auth_accepts_valid_secret(monkeypatch) -> None:
    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )

    response = client.get(
        "/internal-test",
        headers={INTERNAL_SECRET_HEADER: TEST_INTERNAL_API_SECRET},
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_internal_auth_rejects_missing_secret(monkeypatch) -> None:
    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )

    response = client.get("/internal-test")

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}


def test_internal_auth_rejects_invalid_secret(monkeypatch) -> None:
    monkeypatch.setattr(
        dependencies.settings,
        "admin_bot_internal_api_secret",
        SecretStr(TEST_INTERNAL_API_SECRET),
    )

    response = client.get(
        "/internal-test",
        headers={INTERNAL_SECRET_HEADER: "invalid-secret"},
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Not authenticated"}
