from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class ProviderPaymentCreateRequest:
    payment_id: UUID
    order_id: UUID
    amount: int
    currency: str
    reservation_expires_at: datetime


@dataclass(frozen=True)
class ProviderPaymentCreateResult:
    provider_payment_id: str
    payment_url: str


class PaymentProviderError(RuntimeError):
    pass


class PaymentProviderCreationUncertainError(PaymentProviderError):
    pass


class PaymentProvider(Protocol):
    code: str

    async def create_payment(
        self,
        request: ProviderPaymentCreateRequest,
    ) -> ProviderPaymentCreateResult:
        """Create an idempotent payment using request.payment_id as its external key."""

    async def recover_payment(
        self,
        request: ProviderPaymentCreateRequest,
    ) -> ProviderPaymentCreateResult | None:
        """Return a previously created payment after an uncertain create attempt."""
