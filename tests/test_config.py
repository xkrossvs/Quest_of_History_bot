"""Тесты конфигурации приложения."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from minecraft_bot.config import Settings


def test_settings_loads_fields_and_masks_token() -> None:
    settings = Settings(
        BOT_TOKEN="123456:secret-token-value",  # type: ignore[call-arg]
        ADMIN_IDS=[101, 202, 101],  # type: ignore[call-arg]
    )
    assert settings.bot_token.get_secret_value() == "123456:secret-token-value"
    assert "secret-token-value" not in str(settings.bot_token)
    assert settings.admin_id_set == frozenset({101, 202})
    assert settings.database_url == "sqlite+aiosqlite:///data/bot.db"
    assert settings.log_level == "INFO"


def test_settings_requires_bot_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]
