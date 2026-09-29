import hashlib
import hmac
import json
import time
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.dependencies import require_admin_bot_internal_auth
from app.core.config import settings


INTERNAL_SECRET = "admin-internal-secret-1234567890123456"
SIGNING_SECRET = "admin-signing-secret-1234567890123456"
PATH = "/internal/admin/action?source=test"


class FakeNonceRedis:
    def __init__(self) -> None:
        self.used: set[str] = set()

    async def set(self, key: str, value: str, *, ex: int, nx: bool) -> bool | None:
        assert value == "1"
        assert ex > 60
        assert nx is True
        if key in self.used:
            return None
        self.used.add(key)
        return True


@pytest.fixture
def signed_admin_app(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(
        settings, "admin_bot_internal_api_secret", SecretStr(INTERNAL_SECRET)
    )
    monkeypatch.setattr(
        settings, "admin_bot_request_signing_secret", SecretStr(SIGNING_SECRET)
    )
    monkeypatch.setattr(settings, "admin_telegram_user_ids", frozenset({123}))
    app = FastAPI()
    app.state.admin_request_nonce_redis = FakeNonceRedis()

    @app.post(
        "/internal/admin/action",
        dependencies=[Depends(require_admin_bot_internal_auth)],
    )
    async def action() -> dict[str, bool]:
        return {"ok": True}

    return TestClient(app)


def signed_headers(
    body: bytes,
    *,
    timestamp: int | None = None,
    nonce: str | None = None,
    internal_secret: str = INTERNAL_SECRET,
) -> dict[str, str]:
    timestamp_text = str(int(time.time()) if timestamp is None else timestamp)
    nonce_text = uuid4().hex if nonce is None else nonce
    message = b"\n".join(
        (
            timestamp_text.encode("ascii"),
            nonce_text.encode("ascii"),
            b"POST",
            PATH.encode("ascii"),
            hashlib.sha256(body).hexdigest().encode("ascii"),
        )
    )
    return {
        "X-Admin-Bot-Internal-Secret": internal_secret,
        "X-Admin-Bot-Timestamp": timestamp_text,
        "X-Admin-Bot-Nonce": nonce_text,
        "X-Admin-Bot-Signature": hmac.new(
            SIGNING_SECRET.encode(), message, hashlib.sha256
        ).hexdigest(),
        "Content-Type": "application/json",
    }


def test_signed_admin_request_is_accepted_once(signed_admin_app: TestClient) -> None:
    body = json.dumps({"admin": {"telegram_user_id": 123}}).encode()
    headers = signed_headers(body)

    first = signed_admin_app.post(PATH, content=body, headers=headers)
    replay = signed_admin_app.post(PATH, content=body, headers=headers)

    assert first.status_code == 200
    assert replay.status_code == 401


def test_admin_request_rejects_tampering_and_foreign_actor(
    signed_admin_app: TestClient,
) -> None:
    body = json.dumps({"admin": {"telegram_user_id": 123}}).encode()
    tampered = json.dumps({"admin": {"telegram_user_id": 999}}).encode()

    assert (
        signed_admin_app.post(
            PATH, content=tampered, headers=signed_headers(body)
        ).status_code
        == 401
    )
    assert (
        signed_admin_app.post(
            PATH, content=tampered, headers=signed_headers(tampered)
        ).status_code
        == 403
    )


def test_admin_request_rejects_missing_or_stale_signature(
    signed_admin_app: TestClient,
) -> None:
    body = json.dumps({"admin": {"telegram_user_id": 123}}).encode()

    assert (
        signed_admin_app.post(
            PATH, content=body, headers={"X-Admin-Bot-Internal-Secret": INTERNAL_SECRET}
        ).status_code
        == 401
    )
    assert (
        signed_admin_app.post(
            PATH,
            content=body,
            headers=signed_headers(body, timestamp=int(time.time()) - 120),
        ).status_code
        == 401
    )
    assert (
        signed_admin_app.post(
            PATH,
            content=body,
            headers=signed_headers(body, internal_secret="incorrect"),
        ).status_code
        == 401
    )
