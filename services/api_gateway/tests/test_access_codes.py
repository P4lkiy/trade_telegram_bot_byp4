import asyncio
import pytest
from datetime import UTC, datetime, timedelta
from secrets import randbelow

from app.core.config import settings
from app.db.models.access_code import AccessCodeStatus
from app.db.session import async_session_factory, engine
from app.security.access_code_crypto import calculate_access_code_digest
from app.services.access_codes import create_access_code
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
