import hashlib
import hmac
import json
import re
import time

from fastapi import HTTPException, Request, status
from redis.exceptions import RedisError

from app.core.config import settings


NONCE_PATTERN = re.compile(r"^[0-9a-f]{32}$")
SIGNATURE_PATTERN = re.compile(r"^[0-9a-f]{64}$")
MAX_CLOCK_SKEW_SECONDS = 60
NONCE_TTL_SECONDS = 2 * MAX_CLOCK_SKEW_SECONDS + 1


async def verify_admin_request(request: Request) -> None:
    configured_secret = settings.admin_bot_request_signing_secret
    if configured_secret is None:
        if settings.app_env == "prod":
            raise HTTPException(
                status_code=503, detail="Service temporarily unavailable"
            )
        return

    timestamp = request.headers.get("X-Admin-Bot-Timestamp", "")
    nonce = request.headers.get("X-Admin-Bot-Nonce", "")
    signature = request.headers.get("X-Admin-Bot-Signature", "")
    if (
        not timestamp.isascii()
        or not timestamp.isdecimal()
        or len(timestamp) > 11
        or not NONCE_PATTERN.fullmatch(nonce)
        or not SIGNATURE_PATTERN.fullmatch(signature)
    ):
        raise HTTPException(status_code=401, detail="Not authenticated")

    if abs(int(time.time()) - int(timestamp)) > MAX_CLOCK_SKEW_SECONDS:
        raise HTTPException(status_code=401, detail="Not authenticated")

    body = await request.body()
    raw_path = request.scope.get("raw_path") or request.url.path.encode("utf-8")
    query = request.scope.get("query_string", b"")
    target = raw_path + (b"?" + query if query else b"")
    message = b"\n".join(
        (
            timestamp.encode("ascii"),
            nonce.encode("ascii"),
            request.method.upper().encode("ascii"),
            target,
            hashlib.sha256(body).hexdigest().encode("ascii"),
        )
    )
    expected_signature = hmac.new(
        configured_secret.get_secret_value().encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(signature, expected_signature):
        raise HTTPException(status_code=401, detail="Not authenticated")

    if body:
        try:
            payload = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise HTTPException(status_code=401, detail="Not authenticated") from error
        if isinstance(payload, dict) and "admin" in payload:
            actor = payload["admin"]
            actor_id = (
                actor.get("telegram_user_id") if isinstance(actor, dict) else None
            )
            if (
                type(actor_id) is not int
                or actor_id not in settings.admin_telegram_user_ids
            ):
                raise HTTPException(
                    status_code=403, detail="Administrator is not allowed"
                )

    redis = getattr(request.app.state, "admin_request_nonce_redis", None)
    if redis is None:
        raise HTTPException(status_code=503, detail="Service temporarily unavailable")
    try:
        is_new = await redis.set(
            f"admin-request-nonce:{nonce}", "1", ex=NONCE_TTL_SECONDS, nx=True
        )
    except RedisError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable",
        ) from error
    if not is_new:
        raise HTTPException(status_code=401, detail="Not authenticated")
