from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.access_code import AccessCode, AccessCodeStatus
from app.db.models.user import AccessStatus, User
from app.security.access_code_crypto import (
    AccessCodeFormatError,
    calculate_access_code_digest,
    generate_access_code,
)


@dataclass(frozen=True)
class CreatedAccessCode:
    access_code: AccessCode
    raw_code: str


@dataclass(frozen=True)
class RedeemedAccessCode:
    access_code: AccessCode
    user: User


class AccessCodeRedemptionError(ValueError):
    pass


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


async def redeem_access_code(
    session: AsyncSession,
    access_code: str,
    telegram_user_id: int,
    hmac_secret: str,
    now: datetime | None = None,
) -> RedeemedAccessCode:
    try:
        code_digest = calculate_access_code_digest(
            access_code=access_code,
            secret=hmac_secret,
        )
    except AccessCodeFormatError as error:
        raise AccessCodeRedemptionError(
            "Invalid or unavailable access code",
        ) from error

    current_time = datetime.now(UTC) if now is None else now

    user_result = await session.execute(
        select(User).where(User.telegram_user_id == telegram_user_id).with_for_update()
    )
    user = user_result.scalar_one_or_none()

    if user is None or user.access_status != AccessStatus.NO_ACCESS:
        raise AccessCodeRedemptionError("Invalid or unavailable access code")

    access_code_result = await session.execute(
        select(AccessCode)
        .where(AccessCode.code_digest == code_digest)
        .with_for_update()
    )
    stored_access_code = access_code_result.scalar_one_or_none()

    if stored_access_code is None:
        raise AccessCodeRedemptionError("Invalid or unavailable access code")

    if stored_access_code.status != AccessCodeStatus.ACTIVE:
        raise AccessCodeRedemptionError("Invalid or unavailable access code")

    if stored_access_code.expires_at <= current_time:
        raise AccessCodeRedemptionError("Invalid or unavailable access code")

    if (
        stored_access_code.assigned_to_user_id is not None
        and stored_access_code.assigned_to_user_id != user.id
    ):
        raise AccessCodeRedemptionError("Invalid or unavailable access code")

    stored_access_code.status = AccessCodeStatus.REDEEMED
    stored_access_code.redeemed_by_user_id = user.id
    stored_access_code.redeemed_at = current_time
    user.access_status = AccessStatus.CODE_ACTIVATED

    await session.flush()

    return RedeemedAccessCode(
        access_code=stored_access_code,
        user=user,
    )
