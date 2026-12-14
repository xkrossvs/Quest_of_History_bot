"""Подключение к БД, ORM-модели и автомиграция SQLAlchemy 2.0 (async)."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Integer, String, Text, inspect, text
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Базовый класс ORM-моделей."""


class CoordinateRecord(Base):
    """Таблица хранения связок «слово → контент»."""

    __tablename__ = "coordinates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    word: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    content_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="coordinates",
        server_default="coordinates",
    )
    x: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    y: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    z: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_id: Mapped[str | None] = mapped_column(Text, nullable=True)


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    """Создаёт родительскую директорию для файловой БД SQLite, пропуская :memory:."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return
    db_path = url.database
    if not db_path or db_path == ":memory:":
        return
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)


def create_engine_and_sessionmaker(
    database_url: str,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Создаёт асинхронный движок и фабрику сессий для PostgreSQL или SQLite."""
    _ensure_sqlite_parent_dir(database_url)
    engine = create_async_engine(database_url, echo=False)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    return engine, session_factory


def _migrate_coordinates_table(sync_conn: Connection) -> None:
    """Добавляет новые колонки в существующую таблицу coordinates при обновлении схемы."""
    inspector = inspect(sync_conn)
    existing_columns = {col["name"] for col in inspector.get_columns("coordinates")}

    if "content_type" not in existing_columns:
        sync_conn.execute(
            text(
                "ALTER TABLE coordinates "
                "ADD COLUMN content_type VARCHAR(32) NOT NULL DEFAULT 'coordinates'"
            )
        )
    if "payload_text" not in existing_columns:
        sync_conn.execute(text("ALTER TABLE coordinates ADD COLUMN payload_text TEXT"))
    if "file_id" not in existing_columns:
        sync_conn.execute(text("ALTER TABLE coordinates ADD COLUMN file_id TEXT"))


async def init_db(engine: AsyncEngine) -> None:
    """Создаёт таблицы и выполняет безопасную автомиграцию существующей схемы."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_migrate_coordinates_table)
