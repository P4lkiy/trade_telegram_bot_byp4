from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from redis.exceptions import RedisError

from app.core.config import settings
from app.security.webhook import (
    TELEGRAM_SECRET_HEADER,
    verify_telegram_webhook_secret,
    verify_webhook_path_secret,
)
from app.services.telegram_updates import (
    TelegramBotKind,
    TelegramUpdateError,
    TelegramUpdatePublisher,
)


router = APIRouter(prefix="/webhooks/telegram", tags=["telegram-webhooks"])


def get_telegram_update_publisher(request: Request) -> TelegramUpdatePublisher:
    publisher: TelegramUpdatePublisher | None = getattr(
        request.app.state,
        "telegram_update_publisher",
        None,
    )
    if publisher is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook processing is temporarily unavailable",
        )

    return publisher


async def publish_telegram_update(
    *,
    publisher: TelegramUpdatePublisher,
    bot_kind: TelegramBotKind,
    payload: dict[str, Any],
) -> dict[str, bool]:
    try:
        is_new = await publisher.publish(bot_kind=bot_kind, payload=payload)
    except TelegramUpdateError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid Telegram webhook payload",
        ) from error
    except RedisError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook processing is temporarily unavailable",
        ) from error

    return {"ok": True, "duplicate": not is_new}


@router.post("/customer/{path_secret}", status_code=status.HTTP_200_OK)
async def customer_telegram_webhook(
    path_secret: str,
    payload: dict[str, Any],
    publisher: Annotated[
        TelegramUpdatePublisher, Depends(get_telegram_update_publisher)
    ],
    telegram_secret: str | None = Header(default=None, alias=TELEGRAM_SECRET_HEADER),
) -> dict[str, bool]:
    verify_webhook_path_secret(
        received_secret=path_secret,
        expected_secret=settings.customer_webhook_path_secret,
    )
    verify_telegram_webhook_secret(
        received_secret=telegram_secret,
        expected_secret=settings.customer_webhook_secret,
    )

    return await publish_telegram_update(
        publisher=publisher,
        bot_kind="customer",
        payload=payload,
    )


@router.post("/admin/{path_secret}", status_code=status.HTTP_200_OK)
async def admin_telegram_webhook(
    path_secret: str,
    payload: dict[str, Any],
    publisher: Annotated[
        TelegramUpdatePublisher, Depends(get_telegram_update_publisher)
    ],
    telegram_secret: str | None = Header(default=None, alias=TELEGRAM_SECRET_HEADER),
) -> dict[str, bool]:
    verify_webhook_path_secret(
        received_secret=path_secret,
        expected_secret=settings.admin_webhook_path_secret,
    )
    verify_telegram_webhook_secret(
        received_secret=telegram_secret,
        expected_secret=settings.admin_webhook_secret,
    )

    return await publish_telegram_update(
        publisher=publisher,
        bot_kind="admin",
        payload=payload,
    )
