from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_activated_user
from app.db.models.delivery import DeliveryMethod, DeliveryMethodKind
from app.db.models.user import User
from app.db.session import get_db_session
from app.services.delivery_methods import list_active_delivery_methods

router = APIRouter(prefix="/delivery-methods", tags=["delivery-methods"])


class DeliveryMethodResponse(BaseModel):
    id: UUID
    code: str
    kind: DeliveryMethodKind
    title: str
    description: str | None
    price_amount: int
    currency: str


class DeliveryMethodsResponse(BaseModel):
    items: list[DeliveryMethodResponse]


def build_delivery_method_response(
    delivery_method: DeliveryMethod,
) -> DeliveryMethodResponse:
    return DeliveryMethodResponse(
        id=delivery_method.id,
        code=delivery_method.code,
        kind=delivery_method.kind,
        title=delivery_method.title,
        description=delivery_method.description,
        price_amount=delivery_method.price_amount,
        currency=delivery_method.currency,
    )


@router.get("", response_model=DeliveryMethodsResponse)
async def list_delivery_methods(
    _: Annotated[User, Depends(get_current_activated_user)],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> DeliveryMethodsResponse:
    try:
        delivery_methods = await list_active_delivery_methods(db_session)
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return DeliveryMethodsResponse(
        items=[
            build_delivery_method_response(delivery_method)
            for delivery_method in delivery_methods
        ],
    )
