import asyncio
import json
from datetime import UTC, datetime
from uuid import UUID

import httpx
import pytest

from app.clients.api_gateway import (
    INTERNAL_SECRET_HEADER,
    AdminActor,
    ApiGatewayAuthenticationError,
    ApiGatewayClient,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
)


def build_admin_actor() -> AdminActor:
    return AdminActor(
        telegram_user_id=123,
        telegram_username="mark_admin",
        first_name="Mark",
        last_name=None,
        language_code="ru",
    )


def test_create_access_code_sends_protected_request() -> None:
    async def scenario() -> None:
        received_request: httpx.Request | None = None

        async def handler(request: httpx.Request) -> httpx.Response:
            nonlocal received_request
            received_request = request

            return httpx.Response(
                status_code=201,
                json={
                    "id": "00000000-0000-0000-0000-000000000001",
                    "access_code": "ABCD-EFGH-JKLM-NPQR-STUV",
                    "status": "active",
                    "expires_at": "2030-01-08T00:00:00Z",
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )
            issued_code = await client.create_access_code(
                admin=build_admin_actor(),
                expires_in_days=7,
            )

        assert issued_code.id == UUID("00000000-0000-0000-0000-000000000001")
        assert issued_code.access_code == "ABCD-EFGH-JKLM-NPQR-STUV"
        assert issued_code.expires_at == datetime(2030, 1, 8, tzinfo=UTC)

        assert received_request is not None
        assert received_request.method == "POST"
        assert (
            str(received_request.url)
            == "http://api.local:8000/internal/admin/access-codes"
        )
        assert (
            received_request.headers[INTERNAL_SECRET_HEADER] == "test-internal-secret"
        )
        assert json.loads(received_request.content) == {
            "admin": {
                "telegram_user_id": 123,
                "telegram_username": "mark_admin",
                "first_name": "Mark",
                "last_name": None,
                "language_code": "ru",
            },
            "expires_in_days": 7,
        }

    asyncio.run(scenario())


def test_create_access_code_rejects_invalid_internal_secret() -> None:
    async def scenario() -> None:
        async def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(status_code=401)

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="invalid-secret",
            )

            with pytest.raises(ApiGatewayAuthenticationError):
                await client.create_access_code(admin=build_admin_actor())

    asyncio.run(scenario())


def test_create_access_code_handles_unavailable_api() -> None:
    async def scenario() -> None:
        async def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection failed", request=request)

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )

            with pytest.raises(ApiGatewayUnavailableError):
                await client.create_access_code(admin=build_admin_actor())

    asyncio.run(scenario())


def test_create_access_code_rejects_invalid_api_response() -> None:
    async def scenario() -> None:
        async def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                status_code=201,
                json={
                    "id": "not-a-uuid",
                    "access_code": "",
                    "expires_at": "invalid-date",
                },
            )

        async with httpx.AsyncClient(
            base_url="http://api.local:8000",
            transport=httpx.MockTransport(handler),
        ) as http_client:
            client = ApiGatewayClient(
                http_client=http_client,
                internal_api_secret="test-internal-secret",
            )

            with pytest.raises(ApiGatewayResponseError):
                await client.create_access_code(admin=build_admin_actor())

    asyncio.run(scenario())
