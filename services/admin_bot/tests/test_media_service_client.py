from uuid import UUID

import httpx
import pytest

from app.clients.media_service import (
    MediaServiceAuthenticationError,
    MediaServiceClient,
    MediaServiceUploadError,
)

TEST_INTERNAL_SECRET = "media-service-internal-secret-123456"
UPLOAD_ID = UUID("5410c0cf-549e-4a41-8dbd-b97081a28d27")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def build_client(http_client: httpx.AsyncClient) -> MediaServiceClient:
    return MediaServiceClient(
        http_client=http_client,
        internal_api_secret=TEST_INTERNAL_SECRET,
    )


@pytest.mark.anyio
async def test_upload_image_sends_authenticated_binary_request() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/internal/images"
        assert (
            request.headers["x-media-service-internal-secret"] == TEST_INTERNAL_SECRET
        )
        assert request.headers["x-upload-id"] == str(UPLOAD_ID)
        assert request.headers["content-type"] == "image/png"
        assert request.content == b"image-bytes"
        return httpx.Response(
            201,
            json={"image_url": "https://images.example/catalog/image.png"},
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url="http://media-service.local",
    ) as http_client:
        client = build_client(http_client)
        image_url = await client.upload_image(
            upload_id=UPLOAD_ID,
            content=b"image-bytes",
            content_type="image/png",
        )

    assert image_url == "https://images.example/catalog/image.png"


@pytest.mark.anyio
async def test_upload_image_rejects_unauthenticated_response() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(401)),
        base_url="http://media-service.local",
    ) as http_client:
        client = build_client(http_client)
        with pytest.raises(MediaServiceAuthenticationError):
            await client.upload_image(
                upload_id=UPLOAD_ID,
                content=b"image-bytes",
                content_type="image/png",
            )


@pytest.mark.anyio
async def test_upload_image_rejects_invalid_response_payload() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(201, json={})),
        base_url="http://media-service.local",
    ) as http_client:
        client = build_client(http_client)
        with pytest.raises(MediaServiceUploadError):
            await client.upload_image(
                upload_id=UPLOAD_ID,
                content=b"image-bytes",
                content_type="image/png",
            )
