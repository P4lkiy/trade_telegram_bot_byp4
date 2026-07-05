from typing import Any

from fastapi import APIRouter, Header, status

from app.core.config import settings
from app.security.webhook import (
    TELEGRAM_SECRET_HEADER,
    verify_telegram_webhook_secret,
    verify_webhook_path_secret,
)
from app.services.telegram_webhook import handle_admin_update, handle_customer_update


router = APIRouter(prefix="/webhooks/telegram", tags=["telegram-webhooks"])


@router.post("/customer/{path_secret}", status_code=status.HTTP_200_OK)
async def customer_telegram_webhook(
    path_secret: str,
    payload: dict[str, Any],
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

    await handle_customer_update(payload)

    return {"ok": True}


@router.post("/admin/{path_secret}", status_code=status.HTTP_200_OK)
async def admin_telegram_webhook(
    path_secret: str,
    payload: dict[str, Any],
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

    await handle_admin_update(payload)

    return {"ok": True}
