"""Фильтр проверки прав администратора."""

from __future__ import annotations

from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message


class IsAdminFilter(BaseFilter):
    """Пропускает события только от пользователей из `admin_ids`."""

    async def __call__(
        self,
        event: Message | CallbackQuery,
        admin_ids: frozenset[int],
    ) -> bool:
        user = event.from_user
        if user is None:
            return False
        return user.id in admin_ids
