import asyncio
from datetime import UTC, datetime, timedelta
from secrets import randbelow
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.db.models.age_verification import AgeVerificationEvent
from app.db.models.user import AgeStatus
from app.db.session import async_session_factory, engine
from app.services.age_verification import (
    AgeVerificationStatusError,
    decide_user_age_verification,
)
from app.services.users import upsert_telegram_user


def test_age_verification_records_decisions_and_replays_idempotently() -> None:
    async def scenario() -> None:
        suffix = randbelow(1_000_000_000)
        user_telegram_id = 7_000_000_000 + suffix
        admin_telegram_id = 8_000_000_000 + suffix
        verified_at = datetime.now(UTC)

        try:
            async with async_session_factory() as session:
                try:
                    user = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=user_telegram_id,
                        telegram_username="customer",
                        first_name="Customer",
                        last_name=None,
                        language_code="en",
                    )
                    admin = await upsert_telegram_user(
                        session=session,
                        telegram_user_id=admin_telegram_id,
                        telegram_username="admin",
                        first_name="Admin",
                        last_name=None,
                        language_code="en",
                    )

                    verified = await decide_user_age_verification(
                        session=session,
                        telegram_user_id=user_telegram_id,
                        status=AgeStatus.VERIFIED,
                        actor_user_id=admin.id,
                        reason_code="manual_check",
                        now=verified_at,
                    )

                    assert verified is not None
                    assert verified.is_idempotent_replay is False
                    assert verified.user.id == user.id
                    assert verified.user.age_status is AgeStatus.VERIFIED
                    assert verified.event is not None
                    assert verified.event.actor_user_id == admin.id
                    assert verified.event.reason_code == "manual_check"

                    replay = await decide_user_age_verification(
                        session=session,
                        telegram_user_id=user_telegram_id,
                        status=AgeStatus.VERIFIED,
                        actor_user_id=admin.id,
                        now=verified_at + timedelta(seconds=1),
                    )

                    assert replay is not None
                    assert replay.is_idempotent_replay is True
                    assert replay.event is None

                    rejected = await decide_user_age_verification(
                        session=session,
                        telegram_user_id=user_telegram_id,
                        status=AgeStatus.REJECTED,
                        actor_user_id=admin.id,
                        reason_code="underage",
                        now=verified_at + timedelta(seconds=2),
                    )

                    assert rejected is not None
                    assert rejected.user.age_status is AgeStatus.REJECTED
                    events = list(
                        await session.scalars(
                            select(AgeVerificationEvent)
                            .where(AgeVerificationEvent.user_id == user.id)
                            .order_by(AgeVerificationEvent.created_at)
                        ),
                    )
                    assert [event.status for event in events] == [
                        AgeStatus.VERIFIED,
                        AgeStatus.REJECTED,
                    ]
                    assert [event.reason_code for event in events] == [
                        "manual_check",
                        "underage",
                    ]
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_age_verification_rejects_invalid_decisions() -> None:
    async def scenario() -> None:
        now = datetime.now(UTC)

        try:
            async with async_session_factory() as session:
                try:
                    with pytest.raises(AgeVerificationStatusError):
                        await decide_user_age_verification(
                            session=session,
                            telegram_user_id=123,
                            status=AgeStatus.PENDING,
                            actor_user_id=uuid4(),
                            now=now,
                        )

                    with pytest.raises(AgeVerificationStatusError):
                        await decide_user_age_verification(
                            session=session,
                            telegram_user_id=123,
                            status=AgeStatus.REJECTED,
                            actor_user_id=uuid4(),
                            reason_code="Free text is not allowed",
                            now=now,
                        )
                finally:
                    await session.rollback()
        finally:
            await engine.dispose()

    asyncio.run(scenario())
