import hashlib
import hmac

from fastapi import HTTPException, status


MOCK_PAYMENT_SIGNATURE_HEADER = "X-Mock-Payment-Signature"


def build_mock_payment_signature(payload: bytes, secret: str) -> str:
    return hmac.new(
        secret.encode(),
        payload,
        hashlib.sha256,
    ).hexdigest()


def verify_mock_payment_signature(
    payload: bytes,
    received_signature: str | None,
    expected_secret: str,
) -> None:
    expected_signature = build_mock_payment_signature(
        payload=payload,
        secret=expected_secret,
    )

    if received_signature is None or not hmac.compare_digest(
        received_signature,
        expected_signature,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid payment webhook signature",
        )
