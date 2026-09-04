import pytest
from fastapi import HTTPException

from app.security.crypto_pay_webhook import (
    build_crypto_pay_webhook_signature,
    verify_crypto_pay_webhook_signature,
)


def test_crypto_pay_webhook_signature_uses_hashed_api_token() -> None:
    payload = b'{"update_type":"invoice_paid"}'
    api_token = "test-crypto-pay-api-token"
    signature = build_crypto_pay_webhook_signature(
        payload=payload,
        api_token=api_token,
    )

    verify_crypto_pay_webhook_signature(
        payload=payload,
        received_signature=signature,
        api_token=api_token,
    )

    with pytest.raises(HTTPException) as error_info:
        verify_crypto_pay_webhook_signature(
            payload=payload,
            received_signature="invalid",
            api_token=api_token,
        )

    assert error_info.value.status_code == 403
