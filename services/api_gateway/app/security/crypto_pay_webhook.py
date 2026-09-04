import hashlib
import hmac

from fastapi import HTTPException, status


CRYPTO_PAY_SIGNATURE_HEADER = "crypto-pay-api-signature"


def build_crypto_pay_webhook_signature(payload: bytes, api_token: str) -> str:
    signing_key = hashlib.sha256(api_token.encode()).digest()
    return hmac.new(signing_key, payload, hashlib.sha256).hexdigest()


def verify_crypto_pay_webhook_signature(
    payload: bytes,
    received_signature: str | None,
    api_token: str,
) -> None:
    expected_signature = build_crypto_pay_webhook_signature(
        payload=payload,
        api_token=api_token,
    )
    if received_signature is None or not hmac.compare_digest(
        received_signature,
        expected_signature,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid payment webhook signature",
        )
