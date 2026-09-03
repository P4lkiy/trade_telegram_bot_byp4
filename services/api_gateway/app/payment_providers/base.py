from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class ProviderPaymentCreateRequest:
    payment_id: UUID
    order_id: UUID
    amount: int
    currency: str


@dataclass(frozen=True)
class ProviderPaymentCreateResult:
    provider_payment_id: str
    payment_url: str


class PaymentProvider(Protocol):
    code: str

    async def create_payment(
        self,
        request: ProviderPaymentCreateRequest,
    ) -> ProviderPaymentCreateResult: ...
