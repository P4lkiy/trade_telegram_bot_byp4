from starlette.types import ASGIApp, Message, Receive, Scope, Send


class RequestBodyTooLargeError(Exception):
    """Raised when the incoming request body exceeds its configured limit."""


class RequestBodySizeLimitMiddleware:
    """Reject HTTP request bodies larger than the configured limit."""

    def __init__(self, app: ASGIApp, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        content_length = self._get_content_length(scope)
        if content_length is not None and content_length > self.max_body_bytes:
            await self._send_payload_too_large(send)
            return

        received_body_bytes = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received_body_bytes

            message = await receive()
            if message["type"] == "http.request":
                received_body_bytes += len(message.get("body", b""))
                if received_body_bytes > self.max_body_bytes:
                    raise RequestBodyTooLargeError

            return message

        async def tracked_send(message: Message) -> None:
            nonlocal response_started

            if message["type"] == "http.response.start":
                response_started = True

            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except RequestBodyTooLargeError:
            if response_started:
                raise

            await self._send_payload_too_large(send)

    @staticmethod
    def _get_content_length(scope: Scope) -> int | None:
        for name, value in scope["headers"]:
            if name.lower() != b"content-length":
                continue

            try:
                parsed_value = int(value)
            except ValueError:
                return None

            return parsed_value if parsed_value >= 0 else None

        return None

    @staticmethod
    async def _send_payload_too_large(send: Send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send(
            {
                "type": "http.response.body",
                "body": b'{"detail":"Request body is too large"}',
            }
        )
