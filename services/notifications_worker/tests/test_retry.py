from datetime import timedelta

import pytest

from app.retry import build_retry_delay


def test_build_retry_delay_uses_exponential_backoff_with_jitter() -> None:
    first_delay = build_retry_delay(
        attempt_count=1,
        base_delay_seconds=30,
        max_delay_seconds=3600,
    )
    fourth_delay = build_retry_delay(
        attempt_count=4,
        base_delay_seconds=30,
        max_delay_seconds=3600,
    )

    assert timedelta(seconds=15) <= first_delay <= timedelta(seconds=30)
    assert timedelta(seconds=120) <= fourth_delay <= timedelta(seconds=240)


def test_build_retry_delay_rejects_invalid_configuration() -> None:
    with pytest.raises(ValueError, match="attempt_count"):
        build_retry_delay(
            attempt_count=0,
            base_delay_seconds=30,
            max_delay_seconds=3600,
        )
