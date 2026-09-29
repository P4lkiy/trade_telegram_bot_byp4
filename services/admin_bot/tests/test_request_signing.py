import asyncio
import hashlib
import hmac

import httpx

from app.security.request_signing import AdminRequestAuth


def test_admin_request_auth_signs_method_target_and_body() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    async def scenario() -> None:
        async with httpx.AsyncClient(
            base_url="http://api.local",
            transport=httpx.MockTransport(handle),
            auth=AdminRequestAuth("a" * 32),
        ) as client:
            await client.post(
                "/internal/admin/action?source=test",
                json={"admin": {"telegram_user_id": 123}},
            )

    asyncio.run(scenario())

    assert len(seen) == 1
    request = seen[0]
    message = b"\n".join(
        (
            request.headers["X-Admin-Bot-Timestamp"].encode("ascii"),
            request.headers["X-Admin-Bot-Nonce"].encode("ascii"),
            b"POST",
            b"/internal/admin/action?source=test",
            hashlib.sha256(request.content).hexdigest().encode("ascii"),
        )
    )
    assert (
        request.headers["X-Admin-Bot-Signature"]
        == hmac.new(b"a" * 32, message, hashlib.sha256).hexdigest()
    )
