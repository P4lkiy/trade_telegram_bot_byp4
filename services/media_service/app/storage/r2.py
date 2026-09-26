import asyncio
import re
from urllib.parse import quote, unquote, urlsplit
from uuid import UUID

import boto3

from app.core.config import Settings


class R2ObjectStorage:
    def __init__(self, settings: Settings) -> None:
        self._bucket = settings.r2_bucket
        self._public_base_url = settings.r2_public_base_url
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.r2_endpoint,
            aws_access_key_id=settings.r2_access_key_id.get_secret_value(),
            aws_secret_access_key=settings.r2_secret_access_key.get_secret_value(),
            region_name="auto",
        )

    async def upload_image(
        self,
        *,
        upload_id: UUID,
        content: bytes,
        content_type: str,
        extension: str,
    ) -> str:
        object_key = f"catalog/{upload_id}.{extension}"

        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self._bucket,
            Key=object_key,
            Body=content,
            ContentType=content_type,
            CacheControl="public, max-age=31536000, immutable",
        )

        return f"{self._public_base_url}/{quote(object_key)}"

    async def delete_image(self, *, image_url: str) -> None:
        object_key = self._get_object_key(image_url)
        await asyncio.to_thread(
            self._client.delete_object,
            Bucket=self._bucket,
            Key=object_key,
        )

    def _get_object_key(self, image_url: str) -> str:
        expected_prefix = f"{self._public_base_url}/"
        if not image_url.startswith(expected_prefix):
            raise ValueError("Image URL does not belong to this storage")

        object_key = unquote(image_url.removeprefix(expected_prefix))
        if not re.fullmatch(r"catalog/[0-9a-f-]{36}\.webp", object_key):
            raise ValueError("Image URL has an invalid object key")

        parsed_url = urlsplit(image_url)
        if parsed_url.query or parsed_url.fragment:
            raise ValueError("Image URL must not contain query parameters or fragments")

        return object_key
