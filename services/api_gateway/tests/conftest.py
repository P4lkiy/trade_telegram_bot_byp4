import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def isolate_payment_and_admin_signing_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "cash_only_enabled", False)
    monkeypatch.setattr(settings, "admin_bot_request_signing_secret", None)
