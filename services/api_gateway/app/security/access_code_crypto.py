import hashlib
import hmac
import secrets
from uuid import UUID

ACCESS_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
ACCESS_CODE_GROUP_COUNT = 5
ACCESS_CODE_GROUP_LENGTH = 4
ACCESS_CODE_LENGTH = ACCESS_CODE_GROUP_COUNT * ACCESS_CODE_GROUP_LENGTH


class AccessCodeFormatError(ValueError):
    pass


def generate_access_code() -> str:
    normalized_code = "".join(
        secrets.choice(ACCESS_CODE_ALPHABET) for _ in range(ACCESS_CODE_LENGTH)
    )

    return "-".join(
        normalized_code[index : index + ACCESS_CODE_GROUP_LENGTH]
        for index in range(0, ACCESS_CODE_LENGTH, ACCESS_CODE_GROUP_LENGTH)
    )


def derive_access_code(request_id: UUID, secret: str) -> str:
    if not secret:
        raise ValueError("access code HMAC secret must not be empty")
    digest = hmac.new(
        key=secret.encode(),
        msg=b"access-code-issuance-v1:" + request_id.bytes,
        digestmod=hashlib.sha256,
    ).digest()
    normalized_code = "".join(
        ACCESS_CODE_ALPHABET[byte & 31] for byte in digest[:ACCESS_CODE_LENGTH]
    )
    return "-".join(
        normalized_code[index : index + ACCESS_CODE_GROUP_LENGTH]
        for index in range(0, ACCESS_CODE_LENGTH, ACCESS_CODE_GROUP_LENGTH)
    )


def normalize_access_code(access_code: str) -> str:
    normalized_code = "".join(access_code.upper().split()).replace("-", "")

    if len(normalized_code) != ACCESS_CODE_LENGTH:
        raise AccessCodeFormatError("Invalid access code")

    if any(char not in ACCESS_CODE_ALPHABET for char in normalized_code):
        raise AccessCodeFormatError("Invalid access code")

    return normalized_code


def calculate_access_code_digest(
    access_code: str,
    secret: str,
) -> str:
    if not secret:
        raise ValueError("access code HMAC secret must not be empty")

    normalized_code = normalize_access_code(access_code)

    return hmac.new(
        key=secret.encode(),
        msg=normalized_code.encode(),
        digestmod=hashlib.sha256,
    ).hexdigest()
