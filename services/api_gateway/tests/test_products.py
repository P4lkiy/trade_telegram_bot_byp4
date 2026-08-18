import asyncio
from secrets import token_hex
from uuid import UUID

from app.db.models.product import Product, ProductVariant
from app.db.session import async_session_factory, engine
from app.services.products import (
    NewProduct,
    NewProductVariant,
    create_product_with_variant,
)


def test_create_product_with_variant_does_not_commit_transaction() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        product_id: UUID
        variant_id: UUID

        try:
            async with async_session_factory() as session:
                created = await create_product_with_variant(
                    session=session,
                    product_data=NewProduct(
                        slug=f"pod-{suffix}",
                        title="Pod device",
                        description="Test product",
                        sort_order=2,
                    ),
                    variant_data=NewProductVariant(
                        sku=f"POD-{suffix}",
                        title="Mango, 20 mg",
                        price_amount=129900,
                        cost_amount=80000,
                        stock_quantity=10,
                    ),
                )

                product_id = created.product.id
                variant_id = created.variant.id

                assert created.variant.product_id == product_id
                assert created.product.sort_order == 2
                assert created.variant.currency == "EUR"
                assert created.variant.price_amount == 129900
                assert created.variant.cost_amount == 80000
                assert created.variant.stock_quantity == 10

                await session.rollback()

            async with async_session_factory() as verification_session:
                assert await verification_session.get(Product, product_id) is None
                assert (
                    await verification_session.get(ProductVariant, variant_id) is None
                )
        finally:
            await engine.dispose()

    asyncio.run(scenario())
