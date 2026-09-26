import hmac

from fastapi import HTTPException, status


TELEGRAM_SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


def secrets_match(received_secret: str, expected_secret: str) -> bool:
    return hmac.compare_digest(
        received_secret.encode("utf-8"),
        expected_secret.encode("utf-8"),
    )


def verify_telegram_webhook_secret(
    received_secret: str | None,
    expected_secret: str,
) -> None:
    if not received_secret:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing Telegram webhook secret",
        )

    if not secrets_match(received_secret, expected_secret):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Telegram webhook secret",
        )


def verify_webhook_path_secret(
    received_secret: str,
    expected_secret: str,
) -> None:
    if not secrets_match(received_secret, expected_secret):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid webhook path secret",
        )
