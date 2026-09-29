from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.delivery import DeliveryMethod, DeliveryMethodKind


@dataclass(frozen=True)
class NewDeliveryMethod:
    code: str
    kind: DeliveryMethodKind
    title: str
    description: str | None
    price_amount: int
    currency: str = "EUR"
    sort_order: int = 0
    is_active: bool = True


@dataclass(frozen=True)
class DeliveryMethodUpdate:
    code: str | None = None
    kind: DeliveryMethodKind | None = None
    title: str | None = None
    description: str | None = None
    description_is_set: bool = False
    price_amount: int | None = None
    currency: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None


async def list_active_delivery_methods(
    session: AsyncSession,
) -> tuple[DeliveryMethod, ...]:
    statement = (
        select(DeliveryMethod)
        .where(DeliveryMethod.is_active.is_(True))
        .order_by(
            DeliveryMethod.sort_order,
            DeliveryMethod.title,
            DeliveryMethod.id,
        )
    )
    return tuple((await session.scalars(statement)).all())


async def list_admin_delivery_methods(
    session: AsyncSession,
    limit: int,
    offset: int,
    is_active: bool | None = None,
) -> tuple[DeliveryMethod, ...]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")

    if offset < 0:
        raise ValueError("offset must not be negative")

    statement = select(DeliveryMethod)
    if is_active is not None:
        statement = statement.where(DeliveryMethod.is_active.is_(is_active))
    statement = (
        statement.order_by(
            DeliveryMethod.sort_order,
            DeliveryMethod.title,
            DeliveryMethod.id,
        )
        .limit(limit)
        .offset(offset)
    )
    return tuple((await session.scalars(statement)).all())


async def get_delivery_method_by_id(
    session: AsyncSession,
    delivery_method_id: UUID,
) -> DeliveryMethod | None:
    statement = select(DeliveryMethod).where(DeliveryMethod.id == delivery_method_id)
    return (await session.scalars(statement)).one_or_none()


async def create_delivery_method(
    session: AsyncSession,
    delivery_method_data: NewDeliveryMethod,
) -> DeliveryMethod:
    delivery_method = DeliveryMethod(
        code=delivery_method_data.code,
        kind=delivery_method_data.kind,
        title=delivery_method_data.title,
        description=delivery_method_data.description,
        price_amount=delivery_method_data.price_amount,
        currency=delivery_method_data.currency,
        sort_order=delivery_method_data.sort_order,
        is_active=delivery_method_data.is_active,
    )
    session.add(delivery_method)
    await session.flush()

    return delivery_method


async def update_delivery_method(
    session: AsyncSession,
    delivery_method_id: UUID,
    delivery_method_update: DeliveryMethodUpdate,
) -> DeliveryMethod | None:
    statement = (
        select(DeliveryMethod)
        .where(DeliveryMethod.id == delivery_method_id)
        .with_for_update()
    )
    delivery_method = (await session.scalars(statement)).one_or_none()

    if delivery_method is None:
        return None

    if delivery_method_update.code is not None:
        delivery_method.code = delivery_method_update.code

    if delivery_method_update.kind is not None:
        delivery_method.kind = delivery_method_update.kind

    if delivery_method_update.title is not None:
        delivery_method.title = delivery_method_update.title

    if delivery_method_update.description_is_set:
        delivery_method.description = delivery_method_update.description

    if delivery_method_update.price_amount is not None:
        delivery_method.price_amount = delivery_method_update.price_amount

    if delivery_method_update.currency is not None:
        delivery_method.currency = delivery_method_update.currency

    if delivery_method_update.sort_order is not None:
        delivery_method.sort_order = delivery_method_update.sort_order

    if delivery_method_update.is_active is not None:
        delivery_method.is_active = delivery_method_update.is_active

    await session.flush()

    return delivery_method


async def archive_delivery_method(
    session: AsyncSession,
    delivery_method_id: UUID,
) -> DeliveryMethod | None:
    statement = (
        select(DeliveryMethod)
        .where(DeliveryMethod.id == delivery_method_id)
        .with_for_update()
    )
    delivery_method = (await session.scalars(statement)).one_or_none()

    if delivery_method is None:
        return None

    delivery_method.is_active = False
    await session.flush()

    return delivery_method
