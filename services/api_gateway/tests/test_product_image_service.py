import asyncio
from secrets import token_hex

import pytest

from app.db.session import async_session_factory, engine
from app.services.products import (
    NewProduct,
    NewProductImage,
    ProductImageMinimumCountError,
    add_product_image,
    create_product,
    delete_product_image,
    move_product_image,
    replace_product_image,
)


def test_product_image_gallery_mutations() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)
        try:
            async with async_session_factory() as session:
                try:
                    created = await create_product(
                        session,
                        NewProduct(
                            slug=f"gallery-{suffix}",
                            title="Gallery test",
                            description=None,
                            images=(
                                NewProductImage(
                                    image_url=f"https://cdn.example.com/{suffix}/first.jpg"
                                ),
                            ),
                        ),
                    )
                    first = created.product_images[0]
                    second = await add_product_image(
                        session,
                        created.product.id,
                        NewProductImage(
                            image_url=f"https://cdn.example.com/{suffix}/second.jpg",
                            sort_order=1,
                        ),
                    )
                    assert second is not None
                    moved = await move_product_image(session, second.id, 0)
                    assert moved is not None
                    assert moved.sort_order == 0
                    assert first.sort_order == 1

                    replaced = await replace_product_image(
                        session,
                        second.id,
                        f"https://cdn.example.com/{suffix}/replacement.jpg",
                    )
                    assert replaced is not None
                    assert replaced.image_url.endswith("replacement.jpg")

                    await delete_product_image(session, first.id)
                    with pytest.raises(ProductImageMinimumCountError):
                        await delete_product_image(session, second.id)
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
