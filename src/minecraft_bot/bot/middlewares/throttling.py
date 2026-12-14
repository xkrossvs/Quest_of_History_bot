"""Простой анти-флуд middleware для защиты от спама."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject

from minecraft_bot.bot import texts


class ThrottlingMiddleware(BaseMiddleware):
    """Ограничивает частоту текстовых сообщений от одного пользователя."""

    def __init__(self, rate_limit_seconds: float = 0.3) -> None:
        self._rate_limit = rate_limit_seconds
        self._last_seen: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, Message) and event.from_user is not None:
            user_id = event.from_user.id
            now = time.monotonic()
            prev = self._last_seen.get(user_id)
            if prev is not None and (now - prev) < self._rate_limit:
                await event.answer(texts.THROTTLE_WARNING_TEXT)
                return None
            self._last_seen[user_id] = now

        return await handler(event, data)
