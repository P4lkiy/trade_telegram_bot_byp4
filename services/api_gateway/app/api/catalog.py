from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_activated_user
from app.db.models.user import User
from app.db.session import get_db_session
from app.services.catalog import (
    CatalogImage,
    CatalogProduct,
    CatalogVariant,
    get_catalog_product_by_slug,
    list_catalog_products,
)

router = APIRouter(prefix="/catalog", tags=["catalog"])


class CatalogImageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    image_url: str
    sort_order: int


class CatalogVariantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    price_amount: int
    currency: str
    available_quantity: int
    is_active: bool
    is_available: bool
    images: list[CatalogImageResponse]


class CatalogProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    title: str
    description: str | None
    is_available: bool
    images: list[CatalogImageResponse]
    variants: list[CatalogVariantResponse]


class CatalogProductsResponse(BaseModel):
    items: list[CatalogProductResponse]
    limit: int
    offset: int


def build_image_response(image: CatalogImage) -> CatalogImageResponse:
    return CatalogImageResponse(
        image_url=image.image_url,
        sort_order=image.sort_order,
    )


def build_variant_response(
    variant: CatalogVariant,
) -> CatalogVariantResponse:
    return CatalogVariantResponse(
        id=str(variant.id),
        title=variant.title,
        price_amount=variant.price_amount,
        currency=variant.currency,
        available_quantity=variant.available_quantity,
        is_active=variant.is_active,
        is_available=variant.is_available,
        images=[build_image_response(image) for image in variant.images],
    )


def build_product_response(
    product: CatalogProduct,
) -> CatalogProductResponse:
    return CatalogProductResponse(
        id=str(product.id),
        slug=product.slug,
        title=product.title,
        description=product.description,
        is_available=product.is_available,
        images=[build_image_response(image) for image in product.images],
        variants=[build_variant_response(variant) for variant in product.variants],
    )


@router.get("/products", response_model=CatalogProductsResponse)
async def list_products(
    _: Annotated[User, Depends(get_current_activated_user)],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CatalogProductsResponse:
    try:
        products = await list_catalog_products(
            session=db_session,
            limit=limit,
            offset=offset,
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return CatalogProductsResponse(
        items=[build_product_response(product) for product in products],
        limit=limit,
        offset=offset,
    )


@router.get("/products/{slug}", response_model=CatalogProductResponse)
async def get_product(
    slug: str,
    _: Annotated[User, Depends(get_current_activated_user)],
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CatalogProductResponse:
    try:
        product = await get_catalog_product_by_slug(
            session=db_session,
            slug=slug,
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found",
        )

    return build_product_response(product)
