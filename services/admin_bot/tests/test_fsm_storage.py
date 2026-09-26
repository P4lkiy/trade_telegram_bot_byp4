from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage

from app.fsm_storage import create_fsm_storage


def test_fsm_storage_uses_redis_when_configured() -> None:
    storage = create_fsm_storage(
        redis_url="redis://127.0.0.1:6380/0",
        state_ttl_seconds=3600,
    )

    assert isinstance(storage, RedisStorage)


def test_fsm_storage_uses_memory_only_without_redis() -> None:
    storage = create_fsm_storage(redis_url=None, state_ttl_seconds=3600)

    assert isinstance(storage, MemoryStorage)
