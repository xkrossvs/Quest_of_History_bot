"""Глобальный обработчик непредвиденных ошибок роутера."""

from __future__ import annotations

import logging

from aiogram import Router
from aiogram.types import ErrorEvent

from minecraft_bot.bot import texts

logger = logging.getLogger(__name__)
router = Router(name="errors")


@router.error()
async def handle_unexpected_error(event: ErrorEvent) -> None:
    """Логирует неперехваченную ошибку и отвечает пользователю без технических деталей."""
    logger.error("Необработанная ошибка при обработке события: %s", event.exception, exc_info=True)
    update = event.update
    if update.message is not None:
        await update.message.answer(texts.UNEXPECTED_ERROR_TEXT)
    elif update.callback_query is not None:
        await update.callback_query.answer(texts.UNEXPECTED_ERROR_TEXT, show_alert=True)
