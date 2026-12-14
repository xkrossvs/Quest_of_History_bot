"""Сервис управления словами, координатами и произвольным контентом."""

from __future__ import annotations

import re

from minecraft_bot.models import (
    SUPPORTED_MEDIA_TYPES,
    ContentType,
    CoordinateEntry,
    PageResult,
    ParsedCoordinates,
)
from minecraft_bot.repositories.coordinate_repo import CoordinateRepository

MAX_WORD_LENGTH = 100
MAX_COMMENT_LENGTH = 200
_COORD_TOKEN_RE = re.compile(r"^([+-]?\d+)[xXyYzZ]?$")


class InvalidWordError(ValueError):
    """Ошибка некорректного слова (пустое или слишком длинное)."""


class InvalidCoordinatesError(ValueError):
    """Ошибка некорректного формата координат."""


class InvalidContentError(ValueError):
    """Ошибка некорректного или неподдерживаемого содержимого."""


def validate_word(raw: str) -> str:
    """Нормализует края строки, сохраняя регистр, и проверяет допустимость слова."""
    word = raw.strip()
    if not word:
        raise InvalidWordError("Слово не может быть пустым.")
    if len(word) > MAX_WORD_LENGTH:
        raise InvalidWordError(f"Слово не должно превышать {MAX_WORD_LENGTH} символов.")
    return word


def _parse_single_coord(token: str, expected_axis: str) -> int:
    match = _COORD_TOKEN_RE.match(token)
    if match is None:
        raise InvalidCoordinatesError(
            f"Некорректная координата {expected_axis}: ожидается целое число."
        )
    suffix = token[-1].upper()
    if suffix.isalpha() and suffix != expected_axis:
        raise InvalidCoordinatesError(
            f"Координата {expected_axis} указана с неверной буквой «{suffix}»."
        )
    return int(match.group(1))


def parse_coordinates_input(raw: str) -> ParsedCoordinates:
    """Разбирает строку вида `120 64 -340 [комментарий]` в целые X, Y, Z."""
    cleaned = raw.strip()
    if not cleaned:
        raise InvalidCoordinatesError("Введите три целых числа: X Y Z.")

    parts = cleaned.split(maxsplit=3)
    if len(parts) < 3:
        raise InvalidCoordinatesError(
            "Нужно указать минимум три целых числа (X Y Z), например: 120 64 -340"
        )

    x = _parse_single_coord(parts[0], "X")
    y = _parse_single_coord(parts[1], "Y")
    z = _parse_single_coord(parts[2], "Z")

    comment: str | None = None
    if len(parts) == 4:
        raw_comment = parts[3].strip()
        if raw_comment:
            if len(raw_comment) > MAX_COMMENT_LENGTH:
                raise InvalidCoordinatesError(
                    f"Комментарий не должен превышать {MAX_COMMENT_LENGTH} символов."
                )
            comment = raw_comment

    return ParsedCoordinates(x=x, y=y, z=z, comment=comment)


class CoordinateService:
    """Бизнес-логика поиска, сохранения, просмотра и удаления записей."""

    def __init__(self, repo: CoordinateRepository) -> None:
        self._repo = repo

    async def find_by_word(self, raw_word: str) -> CoordinateEntry | None:
        """Ищет слово строго с учётом регистра (убирая только пробелы по краям)."""
        word = raw_word.strip()
        if not word:
            return None
        return await self._repo.get_by_word(word)

    async def word_exists(self, raw_word: str) -> bool:
        """Проверяет, есть ли уже точное совпадение слова в базе."""
        word = validate_word(raw_word)
        return await self._repo.get_by_word(word) is not None

    async def save_word(self, raw_word: str, raw_coords: str) -> CoordinateEntry:
        """Валидирует слово и координаты, затем сохраняет запись координат."""
        word = validate_word(raw_word)
        parsed = parse_coordinates_input(raw_coords)
        return await self._repo.upsert(
            word=word,
            content_type="coordinates",
            x=parsed.x,
            y=parsed.y,
            z=parsed.z,
            comment=parsed.comment,
        )

    async def save_text_or_coordinates(self, raw_word: str, raw_text: str) -> CoordinateEntry:
        """Сохраняет текст как координаты (если формат X Y Z) либо как обычный текст."""
        word = validate_word(raw_word)
        cleaned = raw_text.strip()
        if not cleaned:
            raise InvalidContentError("Текст ответа не может быть пустым.")

        try:
            parsed = parse_coordinates_input(cleaned)
        except InvalidCoordinatesError:
            return await self._repo.upsert(
                word=word,
                content_type="text",
                payload_text=cleaned,
            )

        return await self._repo.upsert(
            word=word,
            content_type="coordinates",
            x=parsed.x,
            y=parsed.y,
            z=parsed.z,
            comment=parsed.comment,
        )

    async def save_media(
        self,
        raw_word: str,
        content_type: ContentType,
        file_id: str,
        caption: str | None = None,
    ) -> CoordinateEntry:
        """Сохраняет медиа-контент (фото, видео, голосовое, файл, стикер и др.)."""
        word = validate_word(raw_word)
        if content_type not in SUPPORTED_MEDIA_TYPES:
            raise InvalidContentError(f"Неподдерживаемый тип медиа: {content_type}")
        cleaned_file_id = file_id.strip()
        if not cleaned_file_id:
            raise InvalidContentError("Отсутствует идентификатор файла Telegram.")
        normalized_caption = caption.strip() if caption and caption.strip() else None

        return await self._repo.upsert(
            word=word,
            content_type=content_type,
            file_id=cleaned_file_id,
            payload_text=normalized_caption,
        )

    async def get_by_id(self, entry_id: int) -> CoordinateEntry | None:
        """Возвращает запись по ID."""
        return await self._repo.get_by_id(entry_id)

    async def delete_word(self, entry_id: int) -> bool:
        """Удаляет слово по ID."""
        return await self._repo.delete_by_id(entry_id)

    async def list_words(self, page: int = 1, page_size: int = 5) -> PageResult:
        """Возвращает страницу со списком сохранённых слов."""
        return await self._repo.list_page(page=page, page_size=page_size)
