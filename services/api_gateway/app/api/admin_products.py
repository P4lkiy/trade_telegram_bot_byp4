from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import require_admin_bot_internal_auth
from app.api.admin_actor import AdminActorRequest
from app.db.session import get_db_session
from app.db.models.product import Product, ProductVariant
from app.services.products import (
    AdminProduct,
    AdminProductImage,
    AdminProductVariant,
    NewProduct,
    NewProductImage,
    NewProductVariant,
    create_product_with_variant,
    get_admin_product_variant_by_id,
    get_admin_product_by_id,
    list_admin_products,
    ProductUpdate,
    update_product,
    archive_product,
    create_product_variant,
    ProductVariantStockQuantityError,
    ProductVariantImageMinimumCountError,
    ProductVariantUpdate,
    add_product_variant_image,
    update_product_variant,
    archive_product_variant,
    delete_product_variant_image,
    move_product_variant_image,
    replace_product_variant_image,
    create_product as create_standalone_product,
    add_product_image,
    replace_product_image,
    move_product_image,
    delete_product_image,
    ProductImageMinimumCountError,
)
from app.services.users import upsert_telegram_user

router = APIRouter(
    prefix="/internal/admin/products",
    tags=["internal-admin-products"],
    dependencies=[Depends(require_admin_bot_internal_auth)],
)


class CreateProductImageRequest(BaseModel):
    image_url: HttpUrl = Field(max_length=2048)
    sort_order: int = Field(default=0, ge=0)


class ProductVariantDataRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    sku: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=256)
    price_amount: int = Field(gt=0)
    cost_amount: int = Field(ge=0)
    stock_quantity: int = Field(ge=0)
    currency: str = Field(
        default="EUR",
        min_length=3,
        max_length=3,
        pattern=r"^[A-Z]{3}$",
    )
    is_active: bool = True
    images: list[CreateProductImageRequest] = Field(min_length=1)


class CreateProductRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    admin: AdminActorRequest
    slug: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )
    title: str = Field(min_length=1, max_length=256)
    description: str | None = Field(default=None, max_length=5000)
    sort_order: int = Field(default=0, ge=0)
    is_active: bool = True
    images: list[CreateProductImageRequest] = Field(min_length=1)
    variant: ProductVariantDataRequest | None = None


class CreateProductVariantRequest(ProductVariantDataRequest):
    admin: AdminActorRequest


class UpdateProductRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    slug: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )
    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=256,
    )
    description: str | None = Field(
        default=None,
        max_length=5000,
    )
    sort_order: int | None = Field(
        default=None,
        ge=0,
    )
    is_active: bool | None = None


class UpdateProductVariantRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    admin: AdminActorRequest
    sku: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
    )
    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=256,
    )
    price_amount: int | None = Field(
        default=None,
        gt=0,
    )
    cost_amount: int | None = Field(
        default=None,
        ge=0,
    )
    stock_quantity: int | None = Field(
        default=None,
        ge=0,
    )
    stock_adjustment_reason: str | None = Field(
        default=None,
        min_length=1,
        max_length=256,
    )
    currency: str | None = Field(
        default=None,
        min_length=3,
        max_length=3,
        pattern=r"^[A-Z]{3}$",
    )
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_stock_adjustment_reason(self) -> "UpdateProductVariantRequest":
        if self.stock_quantity is not None and self.stock_adjustment_reason is None:
            raise ValueError(
                "stock_adjustment_reason is required when stock_quantity changes",
            )

        return self


class AddProductVariantImageRequest(BaseModel):
    image_url: HttpUrl = Field(max_length=2048)
    sort_order: int = Field(ge=0)


class ReplaceProductVariantImageRequest(BaseModel):
    image_url: HttpUrl = Field(max_length=2048)


class MoveProductVariantImageRequest(BaseModel):
    position: int = Field(ge=0)


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    slug: str
    title: str
    description: str | None
    sort_order: int
    is_active: bool


class ProductVariantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    product_id: UUID
    sku: str
    title: str
    price_amount: int
    cost_amount: int
    currency: str
    stock_quantity: int
    is_active: bool


class ProductImageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    image_url: str
    sort_order: int


class CreateProductResponse(BaseModel):
    product: ProductResponse
    variant: ProductVariantResponse | None
    product_images: list[ProductImageResponse]
    variant_images: list[ProductImageResponse]


class CreateProductVariantResponse(BaseModel):
    variant: ProductVariantResponse
    images: list[ProductImageResponse]


class AdminProductVariantResponse(BaseModel):
    id: UUID
    product_id: UUID
    sku: str
    title: str
    price_amount: int
    cost_amount: int
    currency: str
    stock_quantity: int
    reserved_quantity: int
    available_quantity: int
    is_active: bool
    images: list[ProductImageResponse]


class AdminProductResponse(BaseModel):
    id: UUID
    slug: str
    title: str
    description: str | None
    sort_order: int
    is_active: bool
    images: list[ProductImageResponse]
    variants: list[AdminProductVariantResponse]


class AdminProductsResponse(BaseModel):
    items: list[AdminProductResponse]
    limit: int
    offset: int


@router.post(
    "/{product_id}/images",
    response_model=ProductImageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_image_to_product(
    product_id: UUID,
    payload: AddProductVariantImageRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProductImageResponse:
    try:
        image = await add_product_image(
            db_session,
            product_id,
            NewProductImage(str(payload.image_url), payload.sort_order),
        )
        if image is None:
            raise HTTPException(status_code=404, detail="Product not found")
        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=503, detail="Service temporarily unavailable"
        ) from error
    return ProductImageResponse.model_validate(image)


@router.patch("/product-images/{image_id}", response_model=ProductImageResponse)
async def replace_image_for_product(
    image_id: UUID,
    payload: ReplaceProductVariantImageRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProductImageResponse:
    try:
        image = await replace_product_image(
            db_session, image_id, str(payload.image_url)
        )
        if image is None:
            raise HTTPException(status_code=404, detail="Product image not found")
        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=503, detail="Service temporarily unavailable"
        ) from error
    return ProductImageResponse.model_validate(image)


@router.post("/product-images/{image_id}/move", response_model=ProductImageResponse)
async def move_image_for_product(
    image_id: UUID,
    payload: MoveProductVariantImageRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProductImageResponse:
    try:
        image = await move_product_image(db_session, image_id, payload.position)
        if image is None:
            raise HTTPException(status_code=404, detail="Product image not found")
        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=503, detail="Service temporarily unavailable"
        ) from error
    return ProductImageResponse.model_validate(image)


@router.delete("/product-images/{image_id}", status_code=204)
async def delete_image_for_product(
    image_id: UUID,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    try:
        image = await delete_product_image(db_session, image_id)
        if image is None:
            raise HTTPException(status_code=404, detail="Product image not found")
        await db_session.commit()
    except ProductImageMinimumCountError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=409, detail="A product must retain an image"
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=503, detail="Service temporarily unavailable"
        ) from error
    return Response(status_code=204)


@router.post(
    "/variants/{product_variant_id}/images",
    response_model=ProductImageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_image_to_product_variant(
    product_variant_id: UUID,
    payload: AddProductVariantImageRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProductImageResponse:
    try:
        image = await add_product_variant_image(
            session=db_session,
            product_variant_id=product_variant_id,
            image_data=NewProductImage(
                image_url=str(payload.image_url),
                sort_order=payload.sort_order,
            ),
        )
        if image is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product variant not found",
            )
        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return ProductImageResponse.model_validate(image)


@router.patch(
    "/variant-images/{image_id}",
    response_model=ProductImageResponse,
)
async def replace_image_for_product_variant(
    image_id: UUID,
    payload: ReplaceProductVariantImageRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProductImageResponse:
    try:
        image = await replace_product_variant_image(
            session=db_session,
            image_id=image_id,
            image_url=str(payload.image_url),
        )
        if image is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product variant image not found",
            )
        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return ProductImageResponse.model_validate(image)


@router.post(
    "/variant-images/{image_id}/move",
    response_model=ProductImageResponse,
)
async def move_image_for_product_variant(
    image_id: UUID,
    payload: MoveProductVariantImageRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProductImageResponse:
    try:
        image = await move_product_variant_image(
            session=db_session,
            image_id=image_id,
            target_position=payload.position,
        )
        if image is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product variant image not found",
            )
        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return ProductImageResponse.model_validate(image)


@router.delete(
    "/variant-images/{image_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_image_for_product_variant(
    image_id: UUID,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    try:
        image = await delete_product_variant_image(
            session=db_session,
            image_id=image_id,
        )
        if image is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product variant image not found",
            )
        await db_session.commit()
    except ProductVariantImageMinimumCountError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A product variant must retain at least one image",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/variants/by-sku/{sku}",
    response_model=AdminProductVariantResponse,
)
async def get_product_variant_by_sku_for_admin(
    sku: str,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminProductVariantResponse:
    try:
        variant_id = await db_session.scalar(
            select(ProductVariant.id).where(ProductVariant.sku == sku)
        )
        variant = (
            await get_admin_product_variant_by_id(db_session, variant_id)
            if variant_id is not None
            else None
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error
    if variant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Product variant not found"
        )
    return build_admin_product_variant_response(variant)


@router.get(
    "/variants/{product_variant_id}",
    response_model=AdminProductVariantResponse,
)
async def get_product_variant_for_admin(
    product_variant_id: UUID,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminProductVariantResponse:
    try:
        variant = await get_admin_product_variant_by_id(
            session=db_session,
            product_variant_id=product_variant_id,
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    if variant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product variant not found",
        )

    return build_admin_product_variant_response(variant)


def build_admin_product_image_response(
    image: AdminProductImage,
) -> ProductImageResponse:
    return ProductImageResponse(
        id=image.id,
        image_url=image.image_url,
        sort_order=image.sort_order,
    )


def build_admin_product_variant_response(
    variant: AdminProductVariant,
) -> AdminProductVariantResponse:
    return AdminProductVariantResponse(
        id=variant.id,
        product_id=variant.product_id,
        sku=variant.sku,
        title=variant.title,
        price_amount=variant.price_amount,
        cost_amount=variant.cost_amount,
        currency=variant.currency,
        stock_quantity=variant.stock_quantity,
        reserved_quantity=variant.reserved_quantity,
        available_quantity=variant.available_quantity,
        is_active=variant.is_active,
        images=[build_admin_product_image_response(image) for image in variant.images],
    )


def build_admin_product_response(
    product: AdminProduct,
) -> AdminProductResponse:
    return AdminProductResponse(
        id=product.id,
        slug=product.slug,
        title=product.title,
        description=product.description,
        sort_order=product.sort_order,
        is_active=product.is_active,
        images=[build_admin_product_image_response(image) for image in product.images],
        variants=[
            build_admin_product_variant_response(variant)
            for variant in product.variants
        ],
    )


@router.get("", response_model=AdminProductsResponse)
async def list_products_for_admin(
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    recent_first: bool = False,
    is_active: bool | None = None,
    search: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
) -> AdminProductsResponse:
    try:
        products = await list_admin_products(
            session=db_session,
            limit=limit,
            offset=offset,
            recent_first=recent_first,
            is_active=is_active,
            search=search,
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return AdminProductsResponse(
        items=[build_admin_product_response(product) for product in products],
        limit=limit,
        offset=offset,
    )


@router.get(
    "/by-slug/{slug}",
    response_model=AdminProductResponse,
)
async def get_product_by_slug_for_admin(
    slug: str,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminProductResponse:
    try:
        product_id = await db_session.scalar(
            select(Product.id).where(Product.slug == slug)
        )
        product = (
            await get_admin_product_by_id(db_session, product_id)
            if product_id is not None
            else None
        )
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Product not found"
        )
    return build_admin_product_response(product)


@router.get(
    "/{product_id}",
    response_model=AdminProductResponse,
)
async def get_product_for_admin(
    product_id: UUID,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminProductResponse:
    try:
        product = await get_admin_product_by_id(
            session=db_session,
            product_id=product_id,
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

    return build_admin_product_response(product)


@router.post(
    "/{product_id}/variants",
    response_model=CreateProductVariantResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_product_variant_for_admin(
    product_id: UUID,
    payload: CreateProductVariantRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CreateProductVariantResponse:
    try:
        admin = await upsert_admin_user(session=db_session, payload=payload.admin)
        created_variant = await create_product_variant(
            session=db_session,
            product_id=product_id,
            variant_data=NewProductVariant(
                sku=payload.sku,
                title=payload.title,
                price_amount=payload.price_amount,
                cost_amount=payload.cost_amount,
                stock_quantity=payload.stock_quantity,
                images=tuple(
                    NewProductImage(
                        image_url=str(image.image_url),
                        sort_order=image.sort_order,
                    )
                    for image in payload.images
                ),
                currency=payload.currency,
                is_active=payload.is_active,
            ),
            actor_user_id=admin.id,
        )

        if created_variant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )

        await db_session.commit()
    except ValueError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid product variant data",
        ) from error
    except IntegrityError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Product variant SKU already exists",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return CreateProductVariantResponse(
        variant=ProductVariantResponse.model_validate(
            created_variant.variant,
        ),
        images=[
            ProductImageResponse.model_validate(image)
            for image in created_variant.images
        ],
    )


@router.patch(
    "/{product_id}",
    response_model=AdminProductResponse,
)
async def update_product_for_admin(
    product_id: UUID,
    payload: UpdateProductRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminProductResponse:
    if not payload.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one field must be provided",
        )

    try:
        updated_product = await update_product(
            session=db_session,
            product_id=product_id,
            product_update=ProductUpdate(
                slug=payload.slug,
                title=payload.title,
                description=payload.description,
                description_is_set=("description" in payload.model_fields_set),
                sort_order=payload.sort_order,
                is_active=payload.is_active,
            ),
        )

        if updated_product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )

        product = await get_admin_product_by_id(
            session=db_session,
            product_id=updated_product.id,
        )

        if product is None:
            await db_session.rollback()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )

        await db_session.commit()
    except IntegrityError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Product slug already exists",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return build_admin_product_response(product)


@router.patch(
    "/variants/{product_variant_id}",
    response_model=ProductVariantResponse,
)
async def update_product_variant_for_admin(
    product_variant_id: UUID,
    payload: UpdateProductVariantRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProductVariantResponse:
    if not payload.model_fields_set.difference(
        {"admin", "stock_adjustment_reason"},
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one field must be provided",
        )

    try:
        admin = await upsert_admin_user(session=db_session, payload=payload.admin)
        updated_variant = await update_product_variant(
            session=db_session,
            product_variant_id=product_variant_id,
            variant_update=ProductVariantUpdate(
                sku=payload.sku,
                title=payload.title,
                price_amount=payload.price_amount,
                cost_amount=payload.cost_amount,
                stock_quantity=payload.stock_quantity,
                currency=payload.currency,
                is_active=payload.is_active,
            ),
            actor_user_id=admin.id,
            stock_adjustment_reason=payload.stock_adjustment_reason,
        )

        if updated_variant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product variant not found",
            )

        await db_session.commit()
    except ProductVariantStockQuantityError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Stock quantity cannot be below reserved quantity",
        ) from error
    except IntegrityError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Product variant SKU already exists",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return ProductVariantResponse.model_validate(updated_variant)


@router.delete(
    "/variants/{product_variant_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def archive_product_variant_for_admin(
    product_variant_id: UUID,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    try:
        archived_variant = await archive_product_variant(
            session=db_session,
            product_variant_id=product_variant_id,
        )

        if archived_variant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product variant not found",
            )

        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def archive_product_for_admin(
    product_id: UUID,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    try:
        archived_product = await archive_product(
            session=db_session,
            product_id=product_id,
        )

        if archived_product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )

        await db_session.commit()
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "",
    response_model=CreateProductResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_product(
    payload: CreateProductRequest,
    db_session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CreateProductResponse:
    try:
        product_data = NewProduct(
            slug=payload.slug,
            title=payload.title,
            description=payload.description,
            images=tuple(
                NewProductImage(
                    image_url=str(image.image_url),
                    sort_order=image.sort_order,
                )
                for image in payload.images
            ),
            sort_order=payload.sort_order,
            is_active=payload.is_active,
        )

        if payload.variant is None:
            created_product = await create_standalone_product(
                session=db_session,
                product_data=product_data,
            )
            await db_session.commit()
            return CreateProductResponse(
                product=ProductResponse.model_validate(created_product.product),
                variant=None,
                product_images=[
                    ProductImageResponse.model_validate(image)
                    for image in created_product.product_images
                ],
                variant_images=[],
            )

        admin = await upsert_admin_user(session=db_session, payload=payload.admin)
        created = await create_product_with_variant(
            session=db_session,
            product_data=product_data,
            variant_data=NewProductVariant(
                sku=payload.variant.sku,
                title=payload.variant.title,
                price_amount=payload.variant.price_amount,
                cost_amount=payload.variant.cost_amount,
                stock_quantity=payload.variant.stock_quantity,
                images=tuple(
                    NewProductImage(
                        image_url=str(image.image_url),
                        sort_order=image.sort_order,
                    )
                    for image in payload.variant.images
                ),
                currency=payload.variant.currency,
                is_active=payload.variant.is_active,
            ),
            actor_user_id=admin.id,
        )
        await db_session.commit()
    except ValueError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid product data",
        ) from error
    except IntegrityError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Product slug or variant SKU already exists",
        ) from error
    except SQLAlchemyError as error:
        await db_session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error

    return CreateProductResponse(
        product=ProductResponse.model_validate(created.product),
        variant=ProductVariantResponse.model_validate(created.variant),
        product_images=[
            ProductImageResponse.model_validate(image)
            for image in created.product_images
        ],
        variant_images=[
            ProductImageResponse.model_validate(image)
            for image in created.variant_images
        ],
    )


async def upsert_admin_user(
    session: AsyncSession,
    payload: AdminActorRequest,
):
    return await upsert_telegram_user(
        session=session,
        telegram_user_id=payload.telegram_user_id,
        telegram_username=payload.telegram_username,
        first_name=payload.first_name,
        last_name=payload.last_name,
        language_code=payload.language_code,
    )
