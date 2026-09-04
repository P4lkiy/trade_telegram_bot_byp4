from app.payment_providers.base import PaymentProvider
from app.payment_providers.crypto_pay import CryptoPayProvider
from app.payment_providers.mock import MockPaymentProvider
from app.core.config import settings


class PaymentProviderNotConfiguredError(RuntimeError):
    pass


def get_payment_provider(provider_code: str) -> PaymentProvider:
    if provider_code == "mock":
        return MockPaymentProvider()

    if provider_code == "crypto_pay":
        if settings.crypto_pay_api_token is None:
            raise PaymentProviderNotConfiguredError(
                "Crypto Pay API token is missing",
            )

        return CryptoPayProvider(
            api_token=settings.crypto_pay_api_token.get_secret_value(),
            base_url=settings.crypto_pay_base_url,
            accepted_assets=settings.crypto_pay_accepted_assets,
            request_timeout_seconds=settings.crypto_pay_request_timeout_seconds,
        )

    raise PaymentProviderNotConfiguredError(
        "Configured payment provider is unavailable",
    )
