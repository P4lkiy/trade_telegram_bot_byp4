from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_admin_bot_internal_auth
from app.db.models.delivery import DeliveryMethod, DeliveryMethodKind
from app.db.session import get_db_session
from app.services.delivery_methods import (
    DeliveryMethodUpdate,
    NewDeliveryMethod,
    archive_delivery_method,
    create_delivery_method,
    get_delivery_method_by_id,
    list_admin_delivery_methods,
    update_delivery_method,
)

router = APIRouter(
    prefix="/internal/admin/delivery-methods",
    tags=["internal-admin-delivery-methods"],
    dependencies=[Depends(require_admin_bot_internal_auth)],
)


class CreateDeliveryMethodRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    code: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )
    kind: DeliveryMethodKind
    title: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=5000)
    price_amount: int = Field(default=0, ge=0, le=2_147_483_647)
    currency: str = Field(
        default="EUR",
        min_length=3,
        max_length=3,
        pattern=r"^[A-Z]{3}$",
    )
    sort_order: int = Field(default=0, ge=0)
    is_active: bool = True


class UpdateDeliveryMethodRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    code: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )
    kind: DeliveryMethodKind | None = None
    title: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=5000)
    price_amount: int | None = Field(default=None, ge=0, le=2_147_483_647)
    currency: str | None = Field(
        default=None,
        min_length=3,
        max_length=3,
        pattern=r"^[A-Z]{3}$",
    )
    sort_order: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class AdminDeliveryMethodResponse(BaseModel):
    id: UUID
    code: str
    kind: DeliveryMethodKind
    title: str
    description: str | None
    price_amount: int
    currency: str
    sort_order: int
    is_active: bool


class AdminDeliveryMethodsResponse(BaseModel):
    items: list[AdminDeliveryMethodResponse]
    limit: int
    offset: int


def build_admin_delivery_method_response(
    delivery_method: DeliveryMethod,
) -> AdminDeliveryMethodResponse:
    return AdminDeliveryMethodResponse(
        id=delivery_method.id,
        code=delivery_method.code,
        kind=delivery_method.kind,
        title=delivery_method.title,
        description=delivery_method.description,
        price_amount=delivery_method.price_amount,
        currency=delivery_method.currency,
        sort_order=delivery_method.sort_order,
        is_active=delivery_method.is_active,
    )


@router.get("", response_model=AdminDeliveryMethodsResponse)
async def list_delivery_methods_for_admin(
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    is_active: bool | None = None,
) -> AdminDeliveryMethodsResponse:
    try:
        delivery_methods = await list_admin_delivery_methods(
            session=db_session,
            limit=limit,
            offset=offset,
            is_active=is_active,
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return AdminDeliveryMethodsResponse(
        items=[
            build_admin_delivery_method_response(delivery_method)
            for delivery_method in delivery_methods
        ],
        limit=limit,
        offset=offset,
    )


@router.get("/{delivery_method_id}", response_model=AdminDeliveryMethodResponse)
async def get_delivery_method_for_admin(
    delivery_method_id: UUID,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminDeliveryMethodResponse:
    try:
        delivery_method = await get_delivery_method_by_id(
            session=db_session,
            delivery_method_id=delivery_method_id,
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if delivery_method is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delivery method not found",
        )

    return build_admin_delivery_method_response(delivery_method)


@router.post("", response_model=AdminDeliveryMethodResponse, status_code=201)
async def create_delivery_method_for_admin(
    payload: CreateDeliveryMethodRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminDeliveryMethodResponse:
    try:
        delivery_method = await create_delivery_method(
            session=db_session,
            delivery_method_data=NewDeliveryMethod(
                code=payload.code,
                kind=payload.kind,
                title=payload.title,
                description=payload.description,
                price_amount=payload.price_amount,
                currency=payload.currency,
                sort_order=payload.sort_order,
                is_active=payload.is_active,
            ),
        )
        await db_session.commit()
    except IntegrityError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Delivery method code already exists",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return build_admin_delivery_method_response(delivery_method)


@router.patch("/{delivery_method_id}", response_model=AdminDeliveryMethodResponse)
async def update_delivery_method_for_admin(
    delivery_method_id: UUID,
    payload: UpdateDeliveryMethodRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminDeliveryMethodResponse:
    if not payload.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one field must be provided",
        )

    try:
        delivery_method = await update_delivery_method(
            session=db_session,
            delivery_method_id=delivery_method_id,
            delivery_method_update=DeliveryMethodUpdate(
                code=payload.code,
                kind=payload.kind,
                title=payload.title,
                description=payload.description,
                description_is_set=("description" in payload.model_fields_set),
                price_amount=payload.price_amount,
                currency=payload.currency,
                sort_order=payload.sort_order,
                is_active=payload.is_active,
            ),
        )

        if delivery_method is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Delivery method not found",
            )

        await db_session.commit()
    except IntegrityError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Delivery method code already exists",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return build_admin_delivery_method_response(delivery_method)


@router.delete("/{delivery_method_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_delivery_method_for_admin(
    delivery_method_id: UUID,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    try:
        delivery_method = await archive_delivery_method(
            session=db_session,
            delivery_method_id=delivery_method_id,
        )

        if delivery_method is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Delivery method not found",
            )

        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return Response(status_code=status.HTTP_204_NO_CONTENT)
