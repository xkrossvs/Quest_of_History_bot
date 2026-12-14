"""Middleware для обработки событий."""

from minecraft_bot.bot.middlewares.throttling import ThrottlingMiddleware

__all__ = ["ThrottlingMiddleware"]
