from dataclasses import dataclass

import httpx

INTERNAL_SECRET_HEADER = "X-Customer-Bot-Internal-Secret"


class ApiGatewayError(Exception):
    pass


class ApiGatewayUnavailableError(ApiGatewayError):
    pass


class ApiGatewayAuthenticationError(ApiGatewayError):
    pass


class ApiGatewayResponseError(ApiGatewayError):
    pass


@dataclass(frozen=True)
class CustomerTelegramUser:
    telegram_user_id: int
    telegram_username: str | None
    first_name: str
    last_name: str | None
    language_code: str | None


class ApiGatewayClient:
    def __init__(
        self,
        http_client: httpx.AsyncClient,
        internal_api_secret: str,
    ) -> None:
        self._http_client = http_client
        self._internal_api_secret = internal_api_secret

    async def set_preferred_language(
        self,
        user: CustomerTelegramUser,
        preferred_language: str,
    ) -> None:
        try:
            response = await self._http_client.put(
                "/internal/customer/users/preferred-language",
                headers={INTERNAL_SECRET_HEADER: self._internal_api_secret},
                json={
                    "telegram_user_id": user.telegram_user_id,
                    "telegram_username": user.telegram_username,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "language_code": user.language_code,
                    "preferred_language": preferred_language,
                },
            )
        except httpx.HTTPError as error:
            raise ApiGatewayUnavailableError("API Gateway is unavailable") from error

        if response.status_code in {401, 403}:
            raise ApiGatewayAuthenticationError(
                "API Gateway rejected internal authentication"
            )

        if response.status_code != 200:
            raise ApiGatewayResponseError("API Gateway returned an unexpected response")
