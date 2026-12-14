"""Конфигурация приложения через pydantic-settings."""

from __future__ import annotations

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Параметры запуска бота, загружаемые из окружения и файла .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: SecretStr
    admin_ids: list[int] = Field(default_factory=list)
    database_url: str = "sqlite+aiosqlite:///data/bot.db"
    log_level: str = "INFO"

    @property
    def admin_id_set(self) -> frozenset[int]:
        """Возвращает неизменяемое множество ID администраторов для быстрой проверки прав."""
        return frozenset(self.admin_ids)


def load_settings() -> Settings:
    """Загружает и валидирует настройки приложения при старте."""
    return Settings()  # type: ignore[call-arg]  # bot_token поступает из env / .env
