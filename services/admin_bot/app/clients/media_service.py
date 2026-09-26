from uuid import UUID

import httpx


class MediaServiceError(Exception):
    pass


class MediaServiceUnavailableError(MediaServiceError):
    pass


class MediaServiceAuthenticationError(MediaServiceError):
    pass


class MediaServiceUploadError(MediaServiceError):
    pass


class MediaServiceDeleteError(MediaServiceError):
    pass


class MediaServiceClient:
    def __init__(
        self,
        http_client: httpx.AsyncClient,
        internal_api_secret: str,
    ) -> None:
        self._http_client = http_client
        self._internal_api_secret = internal_api_secret

    async def upload_image(
        self,
        *,
        upload_id: UUID,
        content: bytes,
        content_type: str,
    ) -> str:
        try:
            response = await self._http_client.post(
                "/internal/images",
                content=content,
                headers={
                    "Content-Type": content_type,
                    "X-Media-Service-Internal-Secret": self._internal_api_secret,
                    "X-Upload-Id": str(upload_id),
                },
            )
        except httpx.HTTPError as error:
            raise MediaServiceUnavailableError(
                "Media Service is unavailable",
            ) from error

        if response.status_code in {401, 403}:
            raise MediaServiceAuthenticationError(
                "Media Service rejected internal authentication",
            )

        if response.status_code != 201:
            raise MediaServiceUploadError("Media Service rejected the image")

        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise TypeError("Response must be an object")

            image_url = payload["image_url"]
            if not isinstance(image_url, str) or not image_url.startswith("https://"):
                raise ValueError("Response contains an invalid image URL")
        except (KeyError, TypeError, ValueError) as error:
            raise MediaServiceUploadError(
                "Media Service returned an invalid response",
            ) from error

        return image_url

    async def delete_image(self, *, image_url: str) -> None:
        try:
            response = await self._http_client.delete(
                "/internal/images",
                params={"image_url": image_url},
                headers={
                    "X-Media-Service-Internal-Secret": self._internal_api_secret,
                },
            )
        except httpx.HTTPError as error:
            raise MediaServiceUnavailableError(
                "Media Service is unavailable",
            ) from error

        if response.status_code in {401, 403}:
            raise MediaServiceAuthenticationError(
                "Media Service rejected internal authentication",
            )
        if response.status_code != 204:
            raise MediaServiceDeleteError("Media Service could not delete the image")
