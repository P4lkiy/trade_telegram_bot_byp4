import asyncio
import json

import httpx
import pytest

from app.telegram import TelegramDeliveryError, TelegramNotifier


def test_telegram_notifier_sends_text() -> None:
    async def scenario() -> None:
        request_holder: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            request_holder.append(request)
            return httpx.Response(200, json={"ok": True})

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            notifier = TelegramNotifier(client)
            await notifier.send_text(
                bot_token="test-token",
                recipient_telegram_user_id=123,
                text="Test notification",
            )

        assert request_holder[0].url.path == "/bottest-token/sendMessage"
        assert json.loads(request_holder[0].content) == {
            "chat_id": 123,
            "text": "Test notification",
        }

    asyncio.run(scenario())


def test_telegram_notifier_sends_inline_keyboard() -> None:
    async def scenario() -> None:
        request_holder: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            request_holder.append(request)
            return httpx.Response(200, json={"ok": True})

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            notifier = TelegramNotifier(client)
            await notifier.send_text(
                bot_token="test-token",
                recipient_telegram_user_id=123,
                text="New order",
                reply_markup={
                    "inline_keyboard": [
                        [{"text": "Open", "callback_data": "admin:order:123"}]
                    ]
                },
            )

        assert json.loads(request_holder[0].content)["reply_markup"] == {
            "inline_keyboard": [[{"text": "Open", "callback_data": "admin:order:123"}]]
        }

    asyncio.run(scenario())


def test_telegram_notifier_marks_rate_limits_retryable() -> None:
    async def scenario() -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                429,
                json={
                    "ok": False,
                    "description": "Too Many Requests",
                    "parameters": {"retry_after": 7},
                },
            )

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            notifier = TelegramNotifier(client)
            with pytest.raises(TelegramDeliveryError) as error_info:
                await notifier.send_text(
                    bot_token="test-token",
                    recipient_telegram_user_id=123,
                    text="Test notification",
                )

        assert error_info.value.retryable is True
        assert error_info.value.retry_after_seconds == 7

    asyncio.run(scenario())


def test_telegram_notifier_rejects_unsuccessful_2xx_payload() -> None:
    async def scenario() -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"ok": False, "description": "Temporary Telegram error"},
            )

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            notifier = TelegramNotifier(client)
            with pytest.raises(TelegramDeliveryError) as error_info:
                await notifier.send_text(
                    bot_token="test-token",
                    recipient_telegram_user_id=123,
                    text="Test notification",
                )

        assert error_info.value.retryable is True

    asyncio.run(scenario())
