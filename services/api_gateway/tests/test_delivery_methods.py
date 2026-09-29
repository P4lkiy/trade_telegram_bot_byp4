import asyncio
from secrets import token_hex
from uuid import uuid4

from app.db.models.delivery import DeliveryMethodKind
from app.db.session import async_session_factory, engine
from app.services.delivery_methods import (
    DeliveryMethodUpdate,
    NewDeliveryMethod,
    archive_delivery_method,
    create_delivery_method,
    get_delivery_method_by_id,
    list_active_delivery_methods,
    list_admin_delivery_methods,
    update_delivery_method,
)


def test_delivery_method_service_manages_active_and_archived_methods() -> None:
    async def scenario() -> None:
        suffix = token_hex(6)

        try:
            async with async_session_factory() as session:
                try:
                    inactive_method = await create_delivery_method(
                        session=session,
                        delivery_method_data=NewDeliveryMethod(
                            code=f"inactive-{suffix}",
                            kind=DeliveryMethodKind.POSTAL,
                            title="Inactive postal delivery",
                            description="Disabled method",
                            price_amount=1000,
                            sort_order=0,
                            is_active=False,
                        ),
                    )
                    courier_method = await create_delivery_method(
                        session=session,
                        delivery_method_data=NewDeliveryMethod(
                            code=f"courier-{suffix}",
                            kind=DeliveryMethodKind.COURIER,
                            title="Courier delivery",
                            description="Door delivery",
                            price_amount=1500,
                            sort_order=1,
                        ),
                    )
                    pickup_method = await create_delivery_method(
                        session=session,
                        delivery_method_data=NewDeliveryMethod(
                            code=f"pickup-{suffix}",
                            kind=DeliveryMethodKind.PICKUP,
                            title="Store pickup",
                            description="Collect from store",
                            price_amount=0,
                            sort_order=2,
                        ),
                    )

                    active_methods = await list_active_delivery_methods(session)
                    assert [
                        method.code
                        for method in active_methods
                        if suffix in method.code
                    ] == [
                        courier_method.code,
                        pickup_method.code,
                    ]

                    admin_methods = await list_admin_delivery_methods(
                        session=session,
                        limit=100,
                        offset=0,
                    )
                    assert [
                        method.code for method in admin_methods if suffix in method.code
                    ] == [
                        inactive_method.code,
                        courier_method.code,
                        pickup_method.code,
                    ]

                    updated_method = await update_delivery_method(
                        session=session,
                        delivery_method_id=courier_method.id,
                        delivery_method_update=DeliveryMethodUpdate(
                            description=None,
                            description_is_set=True,
                            price_amount=2000,
                        ),
                    )
                    assert updated_method is not None
                    assert updated_method.description is None
                    assert updated_method.price_amount == 2000

                    archived_method = await archive_delivery_method(
                        session=session,
                        delivery_method_id=pickup_method.id,
                    )
                    assert archived_method is not None
                    assert archived_method.is_active is False

                    active_methods = await list_active_delivery_methods(session)
                    assert [
                        method.code
                        for method in active_methods
                        if suffix in method.code
                    ] == [
                        courier_method.code,
                    ]

                    stored_inactive_method = await get_delivery_method_by_id(
                        session=session,
                        delivery_method_id=inactive_method.id,
                    )
                    assert stored_inactive_method is not None
                    assert stored_inactive_method.is_active is False
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_delivery_method_service_returns_none_for_missing_method() -> None:
    async def scenario() -> None:
        try:
            async with async_session_factory() as session:
                try:
                    assert (
                        await get_delivery_method_by_id(
                            session=session,
                            delivery_method_id=uuid4(),
                        )
                        is None
                    )
                    assert (
                        await update_delivery_method(
                            session=session,
                            delivery_method_id=uuid4(),
                            delivery_method_update=DeliveryMethodUpdate(
                                title="Updated"
                            ),
                        )
                        is None
                    )
                    assert (
                        await archive_delivery_method(
                            session=session,
                            delivery_method_id=uuid4(),
                        )
                        is None
                    )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
