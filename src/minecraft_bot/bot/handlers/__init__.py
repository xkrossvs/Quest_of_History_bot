"""Централизованная сборка всех роутеров бота."""

from __future__ import annotations

from aiogram import Router

from minecraft_bot.bot.handlers import admin, errors, player, start


def setup_routers() -> Router:
    """Собирает корневой роутер в строгом порядке приоритета."""
    root = Router(name="root")
    root.include_router(errors.router)
    root.include_router(start.router)
    root.include_router(admin.router)
    root.include_router(player.router)
    return root
