from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import httpx

INTERNAL_SECRET_HEADER = "X-Admin-Bot-Internal-Secret"


class ApiGatewayError(Exception):
    pass


class ApiGatewayUnavailableError(ApiGatewayError):
    pass


class ApiGatewayAuthenticationError(ApiGatewayError):
    pass


class ApiGatewayResponseError(ApiGatewayError):
    pass


@dataclass(frozen=True)
class AdminActor:
    telegram_user_id: int
    telegram_username: str | None
    first_name: str
    last_name: str | None
    language_code: str | None


@dataclass(frozen=True)
class IssuedAccessCode:
    id: UUID
    access_code: str
    expires_at: datetime


class ApiGatewayClient:
    def __init__(
        self,
        http_client: httpx.AsyncClient,
        internal_api_secret: str,
    ) -> None:
        self._http_client = http_client
        self._internal_api_secret = internal_api_secret

    async def create_access_code(
        self,
        admin: AdminActor,
        expires_in_days: int = 7,
    ) -> IssuedAccessCode:
        if not 1 <= expires_in_days <= 30:
            raise ValueError("expires_in_days must be between 1 and 30")

        try:
            response = await self._http_client.post(
                "/internal/admin/access-codes",
                headers={
                    INTERNAL_SECRET_HEADER: self._internal_api_secret,
                },
                json={
                    "admin": {
                        "telegram_user_id": admin.telegram_user_id,
                        "telegram_username": admin.telegram_username,
                        "first_name": admin.first_name,
                        "last_name": admin.last_name,
                        "language_code": admin.language_code,
                    },
                    "expires_in_days": expires_in_days,
                },
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError(
                "API Gateway is unavailable",
            ) from error

        if response.status_code in {401, 403}:
            raise ApiGatewayAuthenticationError(
                "API Gateway rejected internal authentication",
            )

        if response.status_code != 201:
            raise ApiGatewayResponseError(
                "API Gateway returned an unexpected response",
            )

        try:
            payload = response.json()

            if not isinstance(payload, dict):
                raise TypeError("Response must be an object")

            raw_code = payload["access_code"]
            expires_at = payload["expires_at"]

            if not isinstance(raw_code, str) or not raw_code:
                raise TypeError("Response contains an invalid access code")

            if not raw_code:
                raise ValueError("Response contains an empty access code")

            if not isinstance(expires_at, str):
                raise TypeError("Response contains an invalid expiry type")

            parsed_expires_at = datetime.fromisoformat(expires_at)

            if parsed_expires_at.tzinfo is None:
                raise ValueError("Response expiry must be timezone-aware")

            return IssuedAccessCode(
                id=UUID(str(payload["id"])),
                access_code=raw_code,
                expires_at=parsed_expires_at,
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ApiGatewayResponseError(
                "API Gateway returned an invalid response",
            ) from error
