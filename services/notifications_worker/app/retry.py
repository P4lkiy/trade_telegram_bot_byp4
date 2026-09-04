from datetime import timedelta
from random import randint


def build_retry_delay(
    attempt_count: int,
    base_delay_seconds: int,
    max_delay_seconds: int,
) -> timedelta:
    if attempt_count <= 0:
        raise ValueError("attempt_count must be positive")

    if base_delay_seconds <= 0 or max_delay_seconds < base_delay_seconds:
        raise ValueError("retry delay configuration is invalid")

    exponential_delay = min(
        base_delay_seconds * (2 ** (attempt_count - 1)),
        max_delay_seconds,
    )
    jittered_delay = randint(max(1, exponential_delay // 2), exponential_delay)
    return timedelta(seconds=jittered_delay)
