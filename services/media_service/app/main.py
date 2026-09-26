import hmac
from functools import lru_cache
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, Response

from app.core.config import Settings, get_settings
from app.images import ImageValidationError, normalize_image, validate_image
from app.storage.r2 import R2ObjectStorage

SettingsDependency = Annotated[Settings, Depends(get_settings)]
InternalSecretHeader = Annotated[
    str | None,
    Header(alias="X-Media-Service-Internal-Secret"),
]
UploadIdHeader = Annotated[UUID, Header(alias="X-Upload-Id")]
ContentTypeHeader = Annotated[str | None, Header()]


def get_storage() -> R2ObjectStorage:
    return R2ObjectStorage(get_settings())


@lru_cache
def get_cached_storage() -> R2ObjectStorage:
    return get_storage()


def require_internal_auth(
    x_media_service_internal_secret: InternalSecretHeader,
    settings: SettingsDependency,
) -> None:
    expected_secret = settings.media_service_internal_api_secret.get_secret_value()
    if x_media_service_internal_secret is None or not hmac.compare_digest(
        x_media_service_internal_secret,
        expected_secret,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )


app = FastAPI(title="markjanebot-media-service")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/internal/images",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_internal_auth)],
)
async def upload_image(
    request: Request,
    upload_id: UploadIdHeader,
    content_type: ContentTypeHeader,
    settings: SettingsDependency,
    storage: Annotated[R2ObjectStorage, Depends(get_cached_storage)],
) -> JSONResponse:
    declared_size = request.headers.get("content-length")
    if declared_size is not None:
        try:
            if int(declared_size) > settings.media_max_image_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Image is too large",
                )
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Content-Length",
            ) from error

    content = await request.body()
    if len(content) > settings.media_max_image_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Image is too large",
        )

    if content_type is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Content-Type is required",
        )

    try:
        validate_image(
            content,
            content_type,
            settings.media_max_image_pixels,
        )
        normalized_image = normalize_image(
            content,
            width=settings.media_image_width,
            height=settings.media_image_height,
            webp_quality=settings.media_image_webp_quality,
        )
    except ImageValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=str(error),
        ) from error

    image_url = await storage.upload_image(
        upload_id=upload_id,
        content=normalized_image.content,
        content_type=normalized_image.content_type,
        extension=normalized_image.extension,
    )
    return JSONResponse(
        status_code=status.HTTP_201_CREATED, content={"image_url": image_url}
    )


@app.delete(
    "/internal/images",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_internal_auth)],
)
async def delete_image(
    storage: Annotated[R2ObjectStorage, Depends(get_cached_storage)],
    image_url: str = Query(min_length=1, max_length=2048),
) -> Response:
    try:
        await storage.delete_image(image_url=image_url)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid image URL",
        ) from error

    return Response(status_code=status.HTTP_204_NO_CONTENT)
