from app.payment_providers.base import PaymentProvider
from app.payment_providers.mock import MockPaymentProvider


class PaymentProviderNotConfiguredError(RuntimeError):
    pass


def get_payment_provider(provider_code: str) -> PaymentProvider:
    if provider_code == "mock":
        return MockPaymentProvider()

    raise PaymentProviderNotConfiguredError(
        "Configured payment provider is unavailable",
    )
