"""Репозиторий для работы со словами и сохранённым контентом."""

from __future__ import annotations

import math
from typing import Protocol, cast

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from minecraft_bot.models import ContentType, CoordinateEntry, PageResult
from minecraft_bot.repositories.db import CoordinateRecord


class CoordinateRepository(Protocol):
    """Контракт хранилища связок «слово → контент»."""

    async def get_by_word(self, word: str) -> CoordinateEntry | None: ...

    async def get_by_id(self, entry_id: int) -> CoordinateEntry | None: ...

    async def upsert(
        self,
        word: str,
        content_type: ContentType = "coordinates",
        x: int = 0,
        y: int = 0,
        z: int = 0,
        comment: str | None = None,
        payload_text: str | None = None,
        file_id: str | None = None,
    ) -> CoordinateEntry: ...

    async def delete_by_id(self, entry_id: int) -> bool: ...

    async def list_page(self, page: int, page_size: int) -> PageResult: ...


def _to_entry(record: CoordinateRecord) -> CoordinateEntry:
    content_type = cast(ContentType, record.content_type or "coordinates")
    if content_type == "coordinates":
        return CoordinateEntry(
            id=record.id,
            word=record.word,
            content_type="coordinates",
            x=record.x,
            y=record.y,
            z=record.z,
            comment=record.comment,
        )
    return CoordinateEntry(
        id=record.id,
        word=record.word,
        content_type=content_type,
        payload_text=record.payload_text,
        file_id=record.file_id,
    )


class SqlAlchemyCoordinateRepository:
    """Реализация репозитория на базе SQLAlchemy AsyncSession."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_word(self, word: str) -> CoordinateEntry | None:
        """Ищет запись по точному совпадению слова (с учётом регистра)."""
        async with self._session_factory() as session:
            stmt = select(CoordinateRecord).where(CoordinateRecord.word == word)
            record = await session.scalar(stmt)
            return _to_entry(record) if record is not None else None

    async def get_by_id(self, entry_id: int) -> CoordinateEntry | None:
        """Возвращает запись по числовому ID или None."""
        async with self._session_factory() as session:
            record = await session.get(CoordinateRecord, entry_id)
            return _to_entry(record) if record is not None else None

    async def upsert(
        self,
        word: str,
        content_type: ContentType = "coordinates",
        x: int = 0,
        y: int = 0,
        z: int = 0,
        comment: str | None = None,
        payload_text: str | None = None,
        file_id: str | None = None,
    ) -> CoordinateEntry:
        """Создаёт новую запись или полностью перезаписывает существующую."""
        async with self._session_factory() as session:
            stmt = select(CoordinateRecord).where(CoordinateRecord.word == word)
            record = await session.scalar(stmt)
            if record is None:
                record = CoordinateRecord(
                    word=word,
                    content_type=content_type,
                    x=x,
                    y=y,
                    z=z,
                    comment=comment,
                    payload_text=payload_text,
                    file_id=file_id,
                )
                session.add(record)
            else:
                record.content_type = content_type
                record.x = x
                record.y = y
                record.z = z
                record.comment = comment
                record.payload_text = payload_text
                record.file_id = file_id
            await session.commit()
            await session.refresh(record)
            return _to_entry(record)

    async def delete_by_id(self, entry_id: int) -> bool:
        """Удаляет запись по ID. Возвращает True, если запись существовала."""
        async with self._session_factory() as session:
            record = await session.get(CoordinateRecord, entry_id)
            if record is None:
                return False
            await session.delete(record)
            await session.commit()
            return True

    async def list_page(self, page: int, page_size: int) -> PageResult:
        """Возвращает страницу записей с безопасным ограничением номера страницы."""
        safe_page_size = max(1, page_size)
        async with self._session_factory() as session:
            total_count = await session.scalar(select(func.count(CoordinateRecord.id))) or 0
            if total_count == 0:
                return PageResult(items=[], page=1, total_pages=1, total_count=0)

            total_pages = max(1, math.ceil(total_count / safe_page_size))
            safe_page = min(max(1, page), total_pages)
            offset = (safe_page - 1) * safe_page_size

            stmt = (
                select(CoordinateRecord)
                .order_by(CoordinateRecord.id.asc())
                .offset(offset)
                .limit(safe_page_size)
            )
            records = (await session.scalars(stmt)).all()
            return PageResult(
                items=[_to_entry(rec) for rec in records],
                page=safe_page,
                total_pages=total_pages,
                total_count=total_count,
            )
