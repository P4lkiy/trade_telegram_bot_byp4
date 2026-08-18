import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from aiogram.enums import ParseMode

from app.clients.api_gateway import (
    AdminActor,
    ApiGatewayAuthenticationError,
    ApiGatewayResponseError,
    ApiGatewayUnavailableError,
    IssuedAccessCode,
)
from app.routers.admin import handle_create_access_code


class FakeApiGatewayClient:
    def __init__(self) -> None:
        self.create_access_code = AsyncMock()


def build_message() -> SimpleNamespace:
    return SimpleNamespace(
        from_user=SimpleNamespace(
            id=123,
            username="mark_admin",
            first_name="Mark",
            last_name=None,
            language_code="ru",
        ),
        answer=AsyncMock(),
    )


def test_handle_create_access_code_sends_issued_code() -> None:
    async def scenario() -> None:
        message = build_message()
        api_gateway_client = FakeApiGatewayClient()
        api_gateway_client.create_access_code.return_value = IssuedAccessCode(
            id=UUID("00000000-0000-0000-0000-000000000001"),
            access_code="ABCD-EFGH-JKLM-NPQR-STUV",
            expires_at=datetime(2030, 1, 8, tzinfo=UTC),
        )

        await handle_create_access_code(
            message=message,
            api_gateway_client=api_gateway_client,
        )

        api_gateway_client.create_access_code.assert_awaited_once_with(
            admin=AdminActor(
                telegram_user_id=123,
                telegram_username="mark_admin",
                first_name="Mark",
                last_name=None,
                language_code="ru",
            ),
        )
        message.answer.assert_awaited_once_with(
            "Код доступа:\n"
            "<code>ABCD-EFGH-JKLM-NPQR-STUV</code>\n"
            "Действует до: 2030-01-08 00:00 UTC",
            parse_mode=ParseMode.HTML,
        )

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (
            ApiGatewayAuthenticationError("Invalid secret"),
            "Ошибка авторизации внутреннего API. Проверь настройку сервера.",
        ),
        (
            ApiGatewayUnavailableError("Unavailable"),
            "Сервис кодов временно недоступен. Повтори попытку позже.",
        ),
        (
            ApiGatewayResponseError("Invalid response"),
            "Сервис кодов временно недоступен. Повтори попытку позже.",
        ),
    ],
)
def test_handle_create_access_code_shows_safe_error(
    error: Exception,
    expected_message: str,
) -> None:
    async def scenario() -> None:
        message = build_message()
        api_gateway_client = FakeApiGatewayClient()
        api_gateway_client.create_access_code.side_effect = error

        await handle_create_access_code(
            message=message,
            api_gateway_client=api_gateway_client,
        )

        message.answer.assert_awaited_once_with(expected_message)

    asyncio.run(scenario())


def test_handle_create_access_code_ignores_missing_telegram_user() -> None:
    async def scenario() -> None:
        message = SimpleNamespace(
            from_user=None,
            answer=AsyncMock(),
        )
        api_gateway_client = FakeApiGatewayClient()

        await handle_create_access_code(
            message=message,
            api_gateway_client=api_gateway_client,
        )

        api_gateway_client.create_access_code.assert_not_awaited()
        message.answer.assert_not_awaited()

    asyncio.run(scenario())
