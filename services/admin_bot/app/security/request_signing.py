import hashlib
import hmac
import secrets
import time
from collections.abc import Generator

import httpx


class AdminRequestAuth(httpx.Auth):
    requires_request_body = True

    def __init__(self, signing_secret: str) -> None:
        self._signing_secret = signing_secret.encode("utf-8")

    def auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response, None]:
        timestamp = str(int(time.time()))
        nonce = secrets.token_hex(16)
        message = b"\n".join(
            (
                timestamp.encode("ascii"),
                nonce.encode("ascii"),
                request.method.upper().encode("ascii"),
                request.url.raw_path,
                hashlib.sha256(request.content).hexdigest().encode("ascii"),
            )
        )
        signature = hmac.new(self._signing_secret, message, hashlib.sha256).hexdigest()
        request.headers["X-Admin-Bot-Timestamp"] = timestamp
        request.headers["X-Admin-Bot-Nonce"] = nonce
        request.headers["X-Admin-Bot-Signature"] = signature
        yield request
