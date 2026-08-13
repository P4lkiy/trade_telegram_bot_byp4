import asyncio
import pytest
from datetime import UTC, datetime, timedelta
from secrets import randbelow

from app.core.config import settings
from app.db.models.access_code import AccessCodeStatus
from app.db.models.user import AccessStatus
from app.db.session import async_session_factory, engine
from app.security.access_code_crypto import calculate_access_code_digest
from app.services.access_codes import (
    AccessCodeRedemptionError,
    create_access_code,
    redeem_access_code,
)
from app.services.users import upsert_telegram_user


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
