from typing import Any, Literal

from app.core.config import settings

BotKind = Literal["customer", "admin"]


DEFAULT_ALLOWED_UPDATES: tuple[str, ...] = ("message", "callback_query")


def build_webhook_url(
    base_url: str,
    bot_kind: BotKind,
    path_secret: str,
) -> str:
    normalized_base_url = base_url.rstrip("/")

    return f"{normalized_base_url}/webhooks/telegram/{bot_kind}/{path_secret}"


def build_set_webhook_payload(
    webhook_url: str,
    secret_token: str,
    max_connections: int,
    drop_pending_updates: bool = False,
) -> dict[str, Any]:
    return {
        "url": webhook_url,
        "secret_token": secret_token,
        "allowed_updates": list(DEFAULT_ALLOWED_UPDATES),
        "max_connections": max_connections,
        "drop_pending_updates": drop_pending_updates,
    }


def build_customer_set_webhook_payload() -> dict[str, Any]:
    webhook_url = build_webhook_url(
        base_url=settings.public_api_base_url,
        bot_kind="customer",
        path_secret=settings.customer_webhook_path_secret,
    )

    return build_set_webhook_payload(
        webhook_url=webhook_url,
        secret_token=settings.customer_webhook_secret,
        max_connections=settings.telegram_webhook_max_connections,
    )


def build_admin_set_webhook_payload() -> dict[str, Any]:
    webhook_url = build_webhook_url(
        base_url=settings.public_api_base_url,
        bot_kind="admin",
        path_secret=settings.admin_webhook_path_secret,
    )

    return build_set_webhook_payload(
        webhook_url=webhook_url,
        secret_token=settings.admin_webhook_secret,
        max_connections=settings.telegram_webhook_max_connections,
    )
