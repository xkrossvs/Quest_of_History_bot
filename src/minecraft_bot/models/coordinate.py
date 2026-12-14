"""Доменные модели для слов, координат и медиа-контента."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ContentType = Literal[
    "coordinates",
    "text",
    "photo",
    "video",
    "animation",
    "document",
    "audio",
    "voice",
    "video_note",
    "sticker",
]

SUPPORTED_MEDIA_TYPES: frozenset[str] = frozenset(
    {
        "photo",
        "video",
        "animation",
        "document",
        "audio",
        "voice",
        "video_note",
        "sticker",
    }
)


@dataclass(frozen=True, slots=True)
class CoordinateEntry:
    """Сохранённая запись связки «слово → контент» (координаты, текст или медиа)."""

    id: int
    word: str
    content_type: ContentType = "coordinates"
    x: int | None = None
    y: int | None = None
    z: int | None = None
    comment: str | None = None
    payload_text: str | None = None
    file_id: str | None = None

    def format_coords(self) -> str:
        """Форматирует координаты в виде `120X 64Y -340Z` или возвращает пустую строку."""
        if self.x is None or self.y is None or self.z is None:
            return ""
        return f"{self.x}X {self.y}Y {self.z}Z"


@dataclass(frozen=True, slots=True)
class ParsedCoordinates:
    """Результат разбора пользовательского ввода координат."""

    x: int
    y: int
    z: int
    comment: str | None = None


@dataclass(frozen=True, slots=True)
class PageResult:
    """Страница списка записей с метаданными пагинации."""

    items: list[CoordinateEntry]
    page: int
    total_pages: int
    total_count: int
