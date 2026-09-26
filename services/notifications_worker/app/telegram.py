from dataclasses import dataclass
from typing import Any

import httpx


@dataclass(frozen=True)
class TelegramDeliveryError(Exception):
    message: str
    retryable: bool
    retry_after_seconds: int | None = None

    def __str__(self) -> str:
        return self.message


class TelegramNotifier:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def send_text(
        self,
        bot_token: str,
        recipient_telegram_user_id: int,
        text: str,
        reply_markup: dict[str, object] | None = None,
    ) -> None:
        payload: dict[str, object] = {
            "chat_id": recipient_telegram_user_id,
            "text": text,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup

        response = await self._client.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json=payload,
        )
        payload: dict[str, Any] = {}
        try:
            body = response.json()
            if isinstance(body, dict):
                payload = body
        except ValueError:
            pass

        if response.is_success and payload.get("ok") is True:
            return

        retry_after_seconds: int | None = None
        parameters = payload.get("parameters")
        if isinstance(parameters, dict):
            raw_retry_after = parameters.get("retry_after")
            if isinstance(raw_retry_after, int) and raw_retry_after > 0:
                retry_after_seconds = raw_retry_after

        description = payload.get("description")
        error_code = payload.get("error_code")
        status_code = (
            error_code if isinstance(error_code, int) else response.status_code
        )
        message = (
            description
            if isinstance(description, str) and description
            else f"Telegram API returned HTTP {status_code}"
        )
        raise TelegramDeliveryError(
            message=message,
            retryable=(
                status_code == 429
                or status_code >= 500
                or (response.is_success and payload.get("ok") is not True)
            ),
            retry_after_seconds=retry_after_seconds,
        )
