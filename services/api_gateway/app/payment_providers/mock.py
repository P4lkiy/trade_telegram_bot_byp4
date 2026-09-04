from app.payment_providers.base import (
    ProviderPaymentCreateRequest,
    ProviderPaymentCreateResult,
)


class MockPaymentProvider:
    code = "mock"

    async def create_payment(
        self,
        request: ProviderPaymentCreateRequest,
    ) -> ProviderPaymentCreateResult:
        payment_id = str(request.payment_id)

        return ProviderPaymentCreateResult(
            provider_payment_id=f"mock-{payment_id}",
            payment_url=f"https://payments.example.test/mock/{payment_id}",
        )

    async def recover_payment(
        self,
        request: ProviderPaymentCreateRequest,
    ) -> ProviderPaymentCreateResult | None:
        return await self.create_payment(request)
