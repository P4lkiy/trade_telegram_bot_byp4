import asyncio

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from app.core.config import settings
from app.middleware.request_size import RequestBodySizeLimitMiddleware
from app.main import app


client = TestClient(app)


def test_cors_allows_the_configured_miniapp_origin() -> None:
    response = client.options(
        "/auth/telegram-miniapp",
        headers={
            "Origin": settings.miniapp_allowed_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == (
        settings.miniapp_allowed_origin
    )
    assert "access-control-allow-credentials" not in response.headers


def test_cors_rejects_an_unconfigured_origin() -> None:
    response = client.options(
        "/auth/telegram-miniapp",
        headers={
            "Origin": "https://attacker.example",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_trusted_host_middleware_rejects_an_unconfigured_host() -> None:
    response = client.get("/health", headers={"Host": "attacker.example"})

    assert response.status_code == 400
    assert response.text == "Invalid host header"


def test_request_size_middleware_rejects_a_large_content_length() -> None:
    limited_app = FastAPI()
    limited_app.add_middleware(RequestBodySizeLimitMiddleware, max_body_bytes=8)

    @limited_app.post("/")
    async def read_body(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    response = TestClient(limited_app).post("/", content=b"123456789")

    assert response.status_code == 413
    assert response.json() == {"detail": "Request body is too large"}


def test_request_size_middleware_rejects_an_oversized_chunked_body() -> None:
    sent_messages: list[Message] = []
    incoming_messages = iter(
        [
            {"type": "http.request", "body": b"1234", "more_body": True},
            {"type": "http.request", "body": b"5678", "more_body": True},
            {"type": "http.request", "body": b"9", "more_body": False},
        ]
    )

    async def receive() -> Message:
        return next(incoming_messages)

    async def send(message: Message) -> None:
        sent_messages.append(message)

    async def read_every_chunk(
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        while True:
            message = await receive()
            if not message.get("more_body", False):
                return

    middleware = RequestBodySizeLimitMiddleware(read_every_chunk, max_body_bytes=8)

    asyncio.run(
        middleware(
            {"type": "http", "headers": []},
            receive,
            send,
        )
    )

    assert sent_messages[0]["status"] == 413
