import asyncio
import pytest
from datetime import UTC, datetime, timedelta
from secrets import randbelow
from uuid import uuid4

from app.core.config import settings
from app.db.models.access_code import AccessCodeStatus
from app.db.models.user import AccessStatus
from app.db.session import async_session_factory, engine
from app.security.access_code_crypto import calculate_access_code_digest
from app.services.access_codes import (
    AccessCodeRedemptionError,
    AccessCodeIssuanceConflictError,
    AccessCodeRevocationUnavailableError,
    create_access_code,
    create_access_code_idempotent,
    redeem_access_code,
    revoke_access_code,
)
from app.services.users import upsert_telegram_user


def test_idempotent_code_issuance_returns_same_code() -> None:
    async def scenario() -> None:
        telegram_user_id = 4_000_000_000 + randbelow(1_000_000_000)
        request_id = uuid4()
        now = datetime.now(UTC)
        try:
            async with async_session_factory() as session:
                try:
                    issuer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        telegram_username="admin",
                        first_name="Admin",
                        last_name=None,
                        language_code="ru",
                    )
                    other = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id + 1,
                        telegram_username="other",
                        first_name="Other",
                        last_name=None,
                        language_code="ru",
                    )
                    first = await create_access_code_idempotent(
                        session,
                        request_id=request_id,
                        created_by_user_id=issuer.id,
                        expires_at=now + timedelta(days=1),
                        hmac_secret=settings.access_code_hmac_secret,
                    )
                    repeated = await create_access_code_idempotent(
                        session,
                        request_id=request_id,
                        created_by_user_id=issuer.id,
                        expires_at=now + timedelta(days=2),
                        hmac_secret=settings.access_code_hmac_secret,
                    )
                    assert repeated.access_code.id == first.access_code.id
                    assert repeated.raw_code == first.raw_code
                    assert repeated.access_code.expires_at == now + timedelta(days=1)
                    with pytest.raises(AccessCodeIssuanceConflictError):
                        await create_access_code_idempotent(
                            session,
                            request_id=request_id,
                            created_by_user_id=other.id,
                            expires_at=now + timedelta(days=1),
                            hmac_secret=settings.access_code_hmac_secret,
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_revoke_access_code_prevents_redemption_and_preserves_actor() -> None:
    async def scenario() -> None:
        telegram_user_id = 9_000_000_000 + randbelow(1_000_000_000)
        now = datetime.now(UTC)

        try:
            async with async_session_factory() as session:
                try:
                    admin = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        telegram_username="admin",
                        first_name="Admin",
                        last_name=None,
                        language_code="ru",
                    )
                    customer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id + 1,
                        telegram_username="customer",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    created = await create_access_code(
                        session=session,
                        created_by_user_id=admin.id,
                        expires_at=now + timedelta(days=7),
                        hmac_secret=settings.access_code_hmac_secret,
                    )
                    revoked = await revoke_access_code(
                        session,
                        code_id=created.access_code.id,
                        revoked_by_user_id=admin.id,
                        now=now,
                    )
                    assert revoked is not None
                    assert revoked.status is AccessCodeStatus.REVOKED
                    assert revoked.revoked_by_user_id == admin.id
                    assert revoked.revoked_at == now

                    repeated = await revoke_access_code(
                        session,
                        code_id=created.access_code.id,
                        revoked_by_user_id=customer.id,
                        now=now + timedelta(minutes=1),
                    )
                    assert repeated is revoked
                    assert repeated.revoked_by_user_id == admin.id
                    assert repeated.revoked_at == now

                    with pytest.raises(AccessCodeRedemptionError):
                        await redeem_access_code(
                            session=session,
                            access_code=created.raw_code,
                            telegram_user_id=customer.telegram_user_id,
                            hmac_secret=settings.access_code_hmac_secret,
                            now=now,
                        )

                    redeemed_code = await create_access_code(
                        session=session,
                        created_by_user_id=admin.id,
                        expires_at=now + timedelta(days=7),
                        hmac_secret=settings.access_code_hmac_secret,
                    )
                    await redeem_access_code(
                        session=session,
                        access_code=redeemed_code.raw_code,
                        telegram_user_id=customer.telegram_user_id,
                        hmac_secret=settings.access_code_hmac_secret,
                        now=now,
                    )
                    with pytest.raises(AccessCodeRevocationUnavailableError):
                        await revoke_access_code(
                            session,
                            code_id=redeemed_code.access_code.id,
                            revoked_by_user_id=admin.id,
                            now=now,
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_create_access_code_stores_only_digest() -> None:
    async def scenario() -> None:
        telegram_user_id = 8_000_000_000 + randbelow(1_000_000_000)
        expires_at = datetime.now(UTC) + timedelta(days=7)

        try:
            async with async_session_factory() as session:
                try:
                    issuer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        telegram_username="admin",
                        first_name="Admin",
                        last_name=None,
                        language_code="ru",
                    )
                    assigned_user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id + 1,
                        telegram_username="customer",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )

                    created = await create_access_code(
                        session=session,
                        created_by_user_id=issuer.id,
                        assigned_to_user_id=assigned_user.id,
                        expires_at=expires_at,
                        hmac_secret=settings.access_code_hmac_secret,
                    )

                    assert created.access_code.created_by_user_id == issuer.id
                    assert created.access_code.assigned_to_user_id == assigned_user.id
                    assert created.access_code.status is AccessCodeStatus.ACTIVE
                    assert created.access_code.expires_at == expires_at
                    assert created.access_code.code_digest == (
                        calculate_access_code_digest(
                            access_code=created.raw_code,
                            secret=settings.access_code_hmac_secret,
                        )
                    )
                    assert created.access_code.code_digest != created.raw_code
                    with pytest.raises(
                        ValueError,
                        match="expires_at must be timezone-aware",
                    ):
                        await create_access_code(
                            session=session,
                            created_by_user_id=issuer.id,
                            expires_at=datetime.now(),
                            hmac_secret=settings.access_code_hmac_secret,
                        )

                    with pytest.raises(
                        ValueError,
                        match="expires_at must be in the future",
                    ):
                        await create_access_code(
                            session=session,
                            created_by_user_id=issuer.id,
                            expires_at=datetime.now(UTC) - timedelta(seconds=1),
                            hmac_secret=settings.access_code_hmac_secret,
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_redeem_access_code_activates_assigned_user() -> None:
    async def scenario() -> None:
        telegram_user_id = 7_000_000_000 + randbelow(1_000_000_000)
        expires_at = datetime.now(UTC) + timedelta(days=7)
        redemption_time = datetime.now(UTC)

        try:
            async with async_session_factory() as session:
                try:
                    issuer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        telegram_username="admin",
                        first_name="Admin",
                        last_name=None,
                        language_code="ru",
                    )
                    customer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id + 1,
                        telegram_username="customer",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    created = await create_access_code(
                        session=session,
                        created_by_user_id=issuer.id,
                        assigned_to_user_id=customer.id,
                        expires_at=expires_at,
                        hmac_secret=settings.access_code_hmac_secret,
                    )

                    redeemed = await redeem_access_code(
                        session=session,
                        access_code=created.raw_code,
                        telegram_user_id=customer.telegram_user_id,
                        hmac_secret=settings.access_code_hmac_secret,
                        now=redemption_time,
                    )

                    assert redeemed.access_code.id == created.access_code.id
                    assert redeemed.access_code.status is AccessCodeStatus.REDEEMED
                    assert redeemed.access_code.redeemed_by_user_id == customer.id
                    assert redeemed.access_code.redeemed_at == redemption_time
                    assert redeemed.user.id == customer.id
                    assert redeemed.user.access_status is AccessStatus.CODE_ACTIVATED
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_redeem_access_code_rejects_repeated_redemption() -> None:
    async def scenario() -> None:
        telegram_user_id = 6_000_000_000 + randbelow(1_000_000_000)
        expires_at = datetime.now(UTC) + timedelta(days=7)
        redemption_time = datetime.now(UTC)

        try:
            async with async_session_factory() as session:
                try:
                    issuer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        telegram_username="admin",
                        first_name="Admin",
                        last_name=None,
                        language_code="ru",
                    )
                    customer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id + 1,
                        telegram_username="customer",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    created = await create_access_code(
                        session=session,
                        created_by_user_id=issuer.id,
                        assigned_to_user_id=customer.id,
                        expires_at=expires_at,
                        hmac_secret=settings.access_code_hmac_secret,
                    )

                    await redeem_access_code(
                        session=session,
                        access_code=created.raw_code,
                        telegram_user_id=customer.telegram_user_id,
                        hmac_secret=settings.access_code_hmac_secret,
                        now=redemption_time,
                    )

                    with pytest.raises(
                        AccessCodeRedemptionError,
                        match="Invalid or unavailable access code",
                    ):
                        await redeem_access_code(
                            session=session,
                            access_code=created.raw_code,
                            telegram_user_id=customer.telegram_user_id,
                            hmac_secret=settings.access_code_hmac_secret,
                            now=redemption_time,
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_redeem_access_code_rejects_code_assigned_to_another_user() -> None:
    async def scenario() -> None:
        telegram_user_id = 5_000_000_000 + randbelow(1_000_000_000)
        expires_at = datetime.now(UTC) + timedelta(days=7)

        try:
            async with async_session_factory() as session:
                try:
                    issuer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        telegram_username="admin",
                        first_name="Admin",
                        last_name=None,
                        language_code="ru",
                    )
                    assigned_customer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id + 1,
                        telegram_username="assigned_customer",
                        first_name="Assigned",
                        last_name=None,
                        language_code="ru",
                    )
                    other_customer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id + 2,
                        telegram_username="other_customer",
                        first_name="Other",
                        last_name=None,
                        language_code="ru",
                    )
                    created = await create_access_code(
                        session=session,
                        created_by_user_id=issuer.id,
                        assigned_to_user_id=assigned_customer.id,
                        expires_at=expires_at,
                        hmac_secret=settings.access_code_hmac_secret,
                    )

                    with pytest.raises(
                        AccessCodeRedemptionError,
                        match="Invalid or unavailable access code",
                    ):
                        await redeem_access_code(
                            session=session,
                            access_code=created.raw_code,
                            telegram_user_id=other_customer.telegram_user_id,
                            hmac_secret=settings.access_code_hmac_secret,
                        )

                    assert created.access_code.status is AccessCodeStatus.ACTIVE
                    assert other_customer.access_status is AccessStatus.NO_ACCESS
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_redeem_access_code_rejects_expired_code() -> None:
    async def scenario() -> None:
        telegram_user_id = 4_000_000_000 + randbelow(1_000_000_000)
        expires_at = datetime.now(UTC) + timedelta(days=7)

        try:
            async with async_session_factory() as session:
                try:
                    issuer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id,
                        telegram_username="admin",
                        first_name="Admin",
                        last_name=None,
                        language_code="ru",
                    )
                    customer = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=telegram_user_id + 1,
                        telegram_username="customer",
                        first_name="Customer",
                        last_name=None,
                        language_code="ru",
                    )
                    created = await create_access_code(
                        session=session,
                        created_by_user_id=issuer.id,
                        assigned_to_user_id=customer.id,
                        expires_at=expires_at,
                        hmac_secret=settings.access_code_hmac_secret,
                    )

                    with pytest.raises(
                        AccessCodeRedemptionError,
                        match="Invalid or unavailable access code",
                    ):
                        await redeem_access_code(
                            session=session,
                            access_code=created.raw_code,
                            telegram_user_id=customer.telegram_user_id,
                            hmac_secret=settings.access_code_hmac_secret,
                            now=expires_at,
                        )

                    assert created.access_code.status is AccessCodeStatus.ACTIVE
                    assert customer.access_status is AccessStatus.NO_ACCESS
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
