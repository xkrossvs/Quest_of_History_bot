"""Точка входа: сборка зависимостей, инициализация БД и запуск polling."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from minecraft_bot.bot import setup_routers
from minecraft_bot.bot.middlewares import ThrottlingMiddleware
from minecraft_bot.config import Settings, load_settings
from minecraft_bot.repositories import (
    SqlAlchemyCoordinateRepository,
    create_engine_and_sessionmaker,
    init_db,
)
from minecraft_bot.services import CoordinateService


def configure_logging(level_name: str) -> None:
    """Настраивает базовое логирование приложения."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )


def build_dispatcher(
    coordinate_service: CoordinateService,
    admin_ids: frozenset[int],
) -> Dispatcher:
    """Создаёт и настраивает Dispatcher со всеми зависимостями и роутерами."""
    dp = Dispatcher(storage=MemoryStorage())
    dp.workflow_data["coordinate_service"] = coordinate_service
    dp.workflow_data["admin_ids"] = admin_ids
    dp.message.middleware(ThrottlingMiddleware())
    dp.include_router(setup_routers())
    return dp


async def run_bot(settings: Settings) -> None:
    """Инициализирует ресурсы, запускает polling и корректно освобождает соединения."""
    logger = logging.getLogger(__name__)
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    await init_db(engine)

    repo = SqlAlchemyCoordinateRepository(session_factory)
    coordinate_service = CoordinateService(repo)

    bot = Bot(
        token=settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = build_dispatcher(coordinate_service, settings.admin_id_set)

    try:
        logger.info("Бот запускается (админов: %d)...", len(settings.admin_id_set))
        await dp.start_polling(bot)
    finally:
        logger.info("Остановка бота и закрытие соединений...")
        await bot.session.close()
        await engine.dispose()


def main() -> None:
    """Синхронная обёртка для запуска приложения."""
    settings = load_settings()
    configure_logging(settings.log_level)
    try:
        asyncio.run(run_bot(settings))
    except KeyboardInterrupt:
        logging.getLogger(__name__).info("Работа бота прервана пользователем.")


if __name__ == "__main__":
    main()
