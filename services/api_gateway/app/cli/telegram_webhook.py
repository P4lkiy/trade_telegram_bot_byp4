import argparse
import json
from typing import Any

from app.services.telegram_webhook_config import (
    build_admin_set_webhook_payload,
    build_customer_set_webhook_payload,
)


def mask_secret(value: str, visible_chars: int = 6) -> str:
    if len(value) <= visible_chars:
        return "***"

    return f"{value[:visible_chars]}..."


def mask_payload(payload: dict[str, Any]) -> dict[str, Any]:
    masked_payload = payload.copy()

    if "secret_token" in masked_payload:
        masked_payload["secret_token"] = mask_secret(
            str(masked_payload["secret_token"])
        )

    return masked_payload


def build_payload_for_bot(bot_kind: str) -> dict[str, Any]:
    if bot_kind == "customer":
        return build_customer_set_webhook_payload()

    if bot_kind == "admin":
        return build_admin_set_webhook_payload()

    raise ValueError(f"Unsupported bot kind: {bot_kind}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Print Telegram setWebhook payload without sending it.",
    )
    parser.add_argument(
        "bot_kind",
        choices=("customer", "admin"),
        help="Bot webhook payload to print.",
    )
    parser.add_argument(
        "--show-secret",
        action="store_true",
        help="Print secret_token without masking. Use only locally.",
    )

    args = parser.parse_args()

    payload = build_payload_for_bot(args.bot_kind)
    output_payload = payload if args.show_secret else mask_payload(payload)

    print(json.dumps(output_payload, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
