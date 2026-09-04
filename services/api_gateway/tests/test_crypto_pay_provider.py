import asyncio
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest

from app.payment_providers.base import (
    PaymentProviderCreationUncertainError,
    PaymentProviderError,
    ProviderPaymentCreateRequest,
)
from app.payment_providers.crypto_pay import (
    CryptoPayProvider,
    format_fiat_minor_amount,
    parse_fiat_minor_amount,
)


PAYMENT_ID = UUID("00000000-0000-0000-0000-000000000080")
ORDER_ID = UUID("00000000-0000-0000-0000-000000000040")


def test_crypto_pay_provider_creates_fiat_invoice_for_mini_app() -> None:
    async def scenario() -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.method == "POST"
            assert str(request.url) == "https://testnet-pay.crypt.bot/api/createInvoice"
            assert request.headers["Crypto-Pay-API-Token"] == "test-api-token"

            payload = json.loads(request.content)
            assert payload["currency_type"] == "fiat"
            assert payload["fiat"] == "EUR"
            assert payload["amount"] == "2623.00"
            assert payload["accepted_assets"] == "USDT,TON"
            assert payload["payload"] == str(PAYMENT_ID)
            assert payload["allow_comments"] is False
            assert payload["allow_anonymous"] is True
            assert 1 <= payload["expires_in"] <= 600

            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": {
                        "invoice_id": 123456,
                        "mini_app_invoice_url": "https://t.me/CryptoTestnetBot?start=invoice",
                        "bot_invoice_url": "https://t.me/CryptoTestnetBot?start=fallback",
                    },
                },
            )

        provider = CryptoPayProvider(
            api_token="test-api-token",
            base_url="https://testnet-pay.crypt.bot/api",
            accepted_assets=("USDT", "TON"),
            request_timeout_seconds=10,
            transport=httpx.MockTransport(handler),
        )

        result = await provider.create_payment(
            ProviderPaymentCreateRequest(
                payment_id=PAYMENT_ID,
                order_id=ORDER_ID,
                amount=262300,
                currency="EUR",
                reservation_expires_at=datetime.now(UTC) + timedelta(minutes=10),
            ),
        )

        assert result.provider_payment_id == "123456"
        assert result.payment_url == "https://t.me/CryptoTestnetBot?start=invoice"

    asyncio.run(scenario())


def test_crypto_pay_provider_rejects_invalid_response_and_amounts() -> None:
    async def scenario() -> None:
        provider = CryptoPayProvider(
            api_token="test-api-token",
            base_url="https://testnet-pay.crypt.bot/api",
            accepted_assets=("USDT",),
            request_timeout_seconds=10,
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"ok": False}),
            ),
        )

        with pytest.raises(PaymentProviderError):
            await provider.create_payment(
                ProviderPaymentCreateRequest(
                    payment_id=PAYMENT_ID,
                    order_id=ORDER_ID,
                    amount=100,
                    currency="EUR",
                    reservation_expires_at=datetime.now(UTC) + timedelta(minutes=10),
                ),
            )

    asyncio.run(scenario())

    assert format_fiat_minor_amount(amount=262300, currency="EUR") == "2623.00"
    assert parse_fiat_minor_amount(amount="2623.00", currency="EUR") == 262300

    with pytest.raises(ValueError, match="too many decimal places"):
        parse_fiat_minor_amount(amount="1.001", currency="EUR")

    with pytest.raises(PaymentProviderError, match="unsupported"):
        format_fiat_minor_amount(amount=100, currency="JPY")


def test_crypto_pay_provider_recovers_existing_invoice_after_uncertain_creation() -> (
    None
):
    async def scenario() -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.method == "GET"
            assert request.url.path == "/api/getInvoices"
            assert dict(request.url.params) == {"count": "1000", "offset": "0"}

            return httpx.Response(
                200,
                json={
                    "ok": True,
                    "result": {
                        "items": [
                            {
                                "invoice_id": 123456,
                                "payload": str(PAYMENT_ID),
                                "mini_app_invoice_url": (
                                    "https://t.me/CryptoTestnetBot?start=invoice"
                                ),
                            },
                        ],
                    },
                },
            )

        provider = CryptoPayProvider(
            api_token="test-api-token",
            base_url="https://testnet-pay.crypt.bot/api",
            accepted_assets=("USDT",),
            request_timeout_seconds=10,
            transport=httpx.MockTransport(handler),
        )

        result = await provider.recover_payment(
            ProviderPaymentCreateRequest(
                payment_id=PAYMENT_ID,
                order_id=ORDER_ID,
                amount=262300,
                currency="EUR",
                reservation_expires_at=datetime.now(UTC) + timedelta(minutes=10),
            ),
        )

        assert result is not None
        assert result.provider_payment_id == "123456"

    asyncio.run(scenario())


def test_crypto_pay_provider_marks_timeout_as_uncertain() -> None:
    async def scenario() -> None:
        async def failing_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("Timed out", request=request)

        provider = CryptoPayProvider(
            api_token="test-api-token",
            base_url="https://testnet-pay.crypt.bot/api",
            accepted_assets=("USDT",),
            request_timeout_seconds=10,
            transport=httpx.MockTransport(failing_handler),
        )

        with pytest.raises(PaymentProviderCreationUncertainError):
            await provider.create_payment(
                ProviderPaymentCreateRequest(
                    payment_id=PAYMENT_ID,
                    order_id=ORDER_ID,
                    amount=100,
                    currency="EUR",
                    reservation_expires_at=(datetime.now(UTC) + timedelta(minutes=10)),
                ),
            )

    asyncio.run(scenario())
