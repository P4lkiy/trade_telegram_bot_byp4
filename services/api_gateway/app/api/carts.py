from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_activated_user
from app.db.models.user import User
from app.db.session import get_db_session
from app.services.carts import (
    CartContents,
    CartItemQuantityError,
    CartItemUnavailableError,
    clear_cart,
    get_cart_contents,
    set_cart_item_quantity,
)

router = APIRouter(prefix="/cart", tags=["cart"])


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0)


class CartItemResponse(BaseModel):
    product_variant_id: UUID
    product_slug: str
    product_title: str
    variant_title: str
    quantity: int
    price_amount: int
    currency: str
    line_total_amount: int
    available_quantity: int
    is_available: bool
    image_url: str | None


class CartResponse(BaseModel):
    cart_id: UUID | None
    items: list[CartItemResponse]


def build_cart_response(contents: CartContents) -> CartResponse:
    return CartResponse(
        cart_id=contents.cart_id,
        items=[
            CartItemResponse(
                product_variant_id=item.product_variant_id,
                product_slug=item.product_slug,
                product_title=item.product_title,
                variant_title=item.variant_title,
                quantity=item.quantity,
                price_amount=item.price_amount,
                currency=item.currency,
                line_total_amount=item.line_total_amount,
                available_quantity=item.available_quantity,
                is_available=item.is_available,
                image_url=item.image_url,
            )
            for item in contents.items
        ],
    )


@router.get("", response_model=CartResponse)
async def get_current_cart(
    current_user: Annotated[
        User,
        Depends(get_current_activated_user),
    ],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CartResponse:
    try:
        contents = await get_cart_contents(
            session=db_session,
            user_id=current_user.id,
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return build_cart_response(contents)


@router.put(
    "/items/{product_variant_id}",
    response_model=CartResponse,
)
async def set_current_cart_item_quantity(
    product_variant_id: UUID,
    payload: UpdateCartItemRequest,
    current_user: Annotated[
        User,
        Depends(get_current_activated_user),
    ],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CartResponse:
    try:
        await set_cart_item_quantity(
            session=db_session,
            user_id=current_user.id,
            product_variant_id=product_variant_id,
            quantity=payload.quantity,
        )
        contents = await get_cart_contents(
            session=db_session,
            user_id=current_user.id,
        )
        await db_session.commit()
    except CartItemUnavailableError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Product variant is unavailable",
        ) from error
    except CartItemQuantityError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Requested quantity exceeds available stock",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return build_cart_response(contents)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def clear_current_cart(
    current_user: Annotated[
        User,
        Depends(get_current_activated_user),
    ],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    try:
        await clear_cart(
            session=db_session,
            user_id=current_user.id,
        )
        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return Response(status_code=status.HTTP_204_NO_CONTENT)
