from aiogram.fsm.storage.base import BaseStorage
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage


def create_fsm_storage(
    *,
    redis_url: str | None,
    state_ttl_seconds: int,
) -> BaseStorage:
    if redis_url is None:
        return MemoryStorage()

    return RedisStorage.from_url(
        redis_url,
        state_ttl=state_ttl_seconds,
        data_ttl=state_ttl_seconds,
    )
