from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.access_code import AccessCode
from app.security.access_code_crypto import (
    calculate_access_code_digest,
    generate_access_code,
)


@dataclass(frozen=True)
class CreatedAccessCode:
    access_code: AccessCode
    raw_code: str


async def create_access_code(
    session: AsyncSession,
    created_by_user_id: UUID,
    expires_at: datetime,
    hmac_secret: str,
    assigned_to_user_id: UUID | None = None,
) -> CreatedAccessCode:
    if expires_at.tzinfo is None:
        raise ValueError("expires_at must be timezone-aware")

    if expires_at <= datetime.now(UTC):
        raise ValueError("expires_at must be in the future")

    raw_code = generate_access_code()
    code_digest = calculate_access_code_digest(
        access_code=raw_code,
        secret=hmac_secret,
    )
    access_code = AccessCode(
        code_digest=code_digest,
        created_by_user_id=created_by_user_id,
        assigned_to_user_id=assigned_to_user_id,
        expires_at=expires_at,
    )

    session.add(access_code)
    await session.flush()

    return CreatedAccessCode(
        access_code=access_code,
        raw_code=raw_code,
    )
