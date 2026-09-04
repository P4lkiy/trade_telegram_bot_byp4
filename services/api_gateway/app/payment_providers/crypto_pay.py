import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import ClassVar

import httpx

from app.payment_providers.base import (
    PaymentProviderCreationUncertainError,
    PaymentProviderError,
    ProviderPaymentCreateRequest,
    ProviderPaymentCreateResult,
)


CRYPTO_PAY_FIAT_CURRENCIES = frozenset(
    {
        "USD",
        "EUR",
        "RUB",
        "BYN",
        "UAH",
        "GBP",
        "CNY",
        "KZT",
        "UZS",
        "GEL",
        "TRY",
        "AMD",
        "THB",
        "INR",
        "BRL",
        "IDR",
        "AZN",
        "AED",
        "PLN",
        "ILS",
    },
)
CRYPTO_PAY_MAX_INVOICE_EXPIRATION_SECONDS = 2_678_400
CRYPTO_PAY_RECOVERY_SCAN_LIMIT = 1_000
MINOR_UNITS_PER_FIAT_UNIT = 100


@dataclass(frozen=True)
class CryptoPayProvider:
    api_token: str
    base_url: str
    accepted_assets: tuple[str, ...]
    request_timeout_seconds: float
    transport: httpx.AsyncBaseTransport | None = field(
        default=None,
        repr=False,
        compare=False,
    )

    code: ClassVar[str] = "crypto_pay"

    async def create_payment(
        self,
        request: ProviderPaymentCreateRequest,
    ) -> ProviderPaymentCreateResult:
        payload = {
            "currency_type": "fiat",
            "fiat": request.currency,
            "amount": format_fiat_minor_amount(
                amount=request.amount,
                currency=request.currency,
            ),
            "accepted_assets": ",".join(self.accepted_assets),
            "description": "Order payment",
            "payload": str(request.payment_id),
            "allow_comments": False,
            "allow_anonymous": True,
            "expires_in": build_invoice_expiration_seconds(
                request.reservation_expires_at,
            ),
        }

        response_payload = await self._request(
            method="POST",
            path="createInvoice",
            json=payload,
        )

        if (
            not isinstance(response_payload, dict)
            or response_payload.get("ok") is not True
        ):
            raise PaymentProviderError("Crypto Pay invoice creation failed")

        result = response_payload.get("result")
        try:
            return build_provider_payment_result(result)
        except PaymentProviderError as error:
            raise PaymentProviderCreationUncertainError(
                "Crypto Pay invoice response is invalid",
            ) from error

    async def recover_payment(
        self,
        request: ProviderPaymentCreateRequest,
    ) -> ProviderPaymentCreateResult | None:
        response_payload = await self._request(
            method="GET",
            path="getInvoices",
            params={"count": CRYPTO_PAY_RECOVERY_SCAN_LIMIT, "offset": 0},
        )

        if (
            not isinstance(response_payload, dict)
            or response_payload.get("ok") is not True
        ):
            raise PaymentProviderCreationUncertainError(
                "Crypto Pay payment recovery failed",
            )

        result = response_payload.get("result")
        if not isinstance(result, dict):
            raise PaymentProviderCreationUncertainError(
                "Crypto Pay payment recovery response is invalid",
            )

        invoices = result.get("items")
        if not isinstance(invoices, list):
            raise PaymentProviderCreationUncertainError(
                "Crypto Pay payment recovery response is invalid",
            )

        for invoice in invoices:
            if not isinstance(invoice, dict):
                continue

            if invoice.get("payload") != str(request.payment_id):
                continue

            try:
                return build_provider_payment_result(invoice)
            except PaymentProviderError as error:
                raise PaymentProviderCreationUncertainError(
                    "Crypto Pay recovered invoice is invalid",
                ) from error

        return None

    async def _request(
        self,
        method: str,
        path: str,
        json: dict[str, object] | None = None,
        params: dict[str, int] | None = None,
    ) -> object:
        try:
            async with httpx.AsyncClient(
                timeout=self.request_timeout_seconds,
                transport=self.transport,
                trust_env=False,
            ) as client:
                response = await client.request(
                    method,
                    f"{self.base_url}/{path}",
                    headers={"Crypto-Pay-API-Token": self.api_token},
                    json=json,
                    params=params,
                )
                response.raise_for_status()
                return response.json()
        except httpx.TimeoutException as error:
            raise PaymentProviderCreationUncertainError(
                "Crypto Pay request timed out",
            ) from error
        except httpx.TransportError as error:
            raise PaymentProviderCreationUncertainError(
                "Crypto Pay transport failed",
            ) from error
        except httpx.HTTPStatusError as error:
            if error.response.status_code >= 500:
                raise PaymentProviderCreationUncertainError(
                    "Crypto Pay service is unavailable",
                ) from error

            raise PaymentProviderError("Crypto Pay request was rejected") from error
        except ValueError as error:
            raise PaymentProviderCreationUncertainError(
                "Crypto Pay response is invalid",
            ) from error


def build_provider_payment_result(result: object) -> ProviderPaymentCreateResult:
    if not isinstance(result, dict):
        raise PaymentProviderError("Crypto Pay invoice response is invalid")

    invoice_id = result.get("invoice_id")
    if (
        not isinstance(invoice_id, int)
        or isinstance(invoice_id, bool)
        or invoice_id <= 0
    ):
        raise PaymentProviderError("Crypto Pay invoice ID is invalid")

    payment_url = next(
        (
            url
            for field_name in (
                "mini_app_invoice_url",
                "bot_invoice_url",
                "web_app_invoice_url",
            )
            if isinstance(url := result.get(field_name), str)
            and url.startswith("https://")
        ),
        None,
    )
    if payment_url is None:
        raise PaymentProviderError("Crypto Pay invoice URL is invalid")

    return ProviderPaymentCreateResult(
        provider_payment_id=str(invoice_id),
        payment_url=payment_url,
    )


def format_fiat_minor_amount(amount: int, currency: str) -> str:
    validate_crypto_pay_fiat_currency(currency)
    if amount <= 0:
        raise PaymentProviderError("Payment amount must be positive")

    whole_units, minor_units = divmod(amount, MINOR_UNITS_PER_FIAT_UNIT)
    return f"{whole_units}.{minor_units:02d}"


def parse_fiat_minor_amount(amount: str, currency: str) -> int:
    validate_crypto_pay_fiat_currency(currency)
    try:
        decimal_amount = Decimal(amount)
    except (InvalidOperation, ValueError) as error:
        raise ValueError("Crypto Pay amount is invalid") from error

    if not decimal_amount.is_finite() or decimal_amount <= 0:
        raise ValueError("Crypto Pay amount is invalid")

    minor_amount = decimal_amount * MINOR_UNITS_PER_FIAT_UNIT
    if minor_amount != minor_amount.to_integral_value():
        raise ValueError("Crypto Pay amount has too many decimal places")

    return int(minor_amount)


def build_invoice_expiration_seconds(reservation_expires_at: datetime) -> int:
    if (
        reservation_expires_at.tzinfo is None
        or reservation_expires_at.utcoffset() is None
    ):
        raise PaymentProviderError("Payment reservation expiry must be timezone-aware")

    remaining_seconds = math.ceil(
        (reservation_expires_at - datetime.now(UTC)).total_seconds(),
    )
    if not 1 <= remaining_seconds <= CRYPTO_PAY_MAX_INVOICE_EXPIRATION_SECONDS:
        raise PaymentProviderError("Payment reservation is unavailable")

    return remaining_seconds


def validate_crypto_pay_fiat_currency(currency: str) -> None:
    if currency not in CRYPTO_PAY_FIAT_CURRENCIES:
        raise PaymentProviderError("Crypto Pay fiat currency is unsupported")
