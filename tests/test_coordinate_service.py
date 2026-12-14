"""Тесты парсинга, сохранения любого контента и автомиграции SQLite."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text

from minecraft_bot.repositories import (
    SqlAlchemyCoordinateRepository,
    create_engine_and_sessionmaker,
    init_db,
)
from minecraft_bot.services import (
    CoordinateService,
    InvalidContentError,
    InvalidCoordinatesError,
    InvalidWordError,
    parse_coordinates_input,
    validate_word,
)


@pytest.fixture
async def coordinate_service() -> AsyncIterator[CoordinateService]:
    engine, session_factory = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    await init_db(engine)
    repo = SqlAlchemyCoordinateRepository(session_factory)
    service = CoordinateService(repo)
    try:
        yield service
    finally:
        await engine.dispose()


def test_parse_coordinates_with_comment_and_suffixes() -> None:
    parsed_plain = parse_coordinates_input("120 64 -340 Портал в Незер")
    assert (parsed_plain.x, parsed_plain.y, parsed_plain.z) == (120, 64, -340)
    assert parsed_plain.comment == "Портал в Незер"

    parsed_letters = parse_coordinates_input("10x 20Y -30z")
    assert (parsed_letters.x, parsed_letters.y, parsed_letters.z) == (10, 20, -30)
    assert parsed_letters.comment is None


@pytest.mark.parametrize(
    "raw_input",
    [
        "",
        "10 20",
        "10 abc 30",
        "10Y 20X 30Z",
        "12.5 64 -10",
    ],
)
def test_parse_coordinates_rejects_invalid_input(raw_input: str) -> None:
    with pytest.raises(InvalidCoordinatesError):
        parse_coordinates_input(raw_input)


def test_validate_word_preserves_case_and_rejects_empty() -> None:
    assert validate_word("  База  ") == "База"
    with pytest.raises(InvalidWordError):
        validate_word("   ")
    with pytest.raises(InvalidWordError):
        validate_word("а" * 101)


async def test_service_case_sensitive_lookup_and_formatting(
    coordinate_service: CoordinateService,
) -> None:
    saved = await coordinate_service.save_word("Алмаз", "120 64 -340 Пещера")
    assert saved.content_type == "coordinates"
    assert saved.format_coords() == "120X 64Y -340Z"
    assert saved.comment == "Пещера"

    found_exact = await coordinate_service.find_by_word("  Алмаз ")
    assert found_exact is not None
    assert found_exact.id == saved.id
    assert found_exact.format_coords() == "120X 64Y -340Z"

    assert await coordinate_service.find_by_word("алмаз") is None
    assert await coordinate_service.find_by_word("АЛМАЗ") is None


async def test_service_saves_arbitrary_text_media_and_clears_old_fields(
    coordinate_service: CoordinateService,
) -> None:
    # 1. Координаты распознаются как coordinates
    coord_entry = await coordinate_service.save_text_or_coordinates("Ферма", "10 64 -20 Железо")
    assert coord_entry.content_type == "coordinates"
    assert coord_entry.format_coords() == "10X 64Y -20Z"

    # 2. Перезапись на фото очищает x/y/z и сохраняет file_id
    photo_entry = await coordinate_service.save_media(
        "Ферма",
        content_type="photo",
        file_id="AgACAgIAAxkBAAI123",
        caption="  Скриншот фермы  ",
    )
    assert photo_entry.content_type == "photo"
    assert photo_entry.file_id == "AgACAgIAAxkBAAI123"
    assert photo_entry.payload_text == "Скриншот фермы"
    assert photo_entry.x is None
    assert photo_entry.format_coords() == ""

    # 3. Перезапись на произвольный текст очищает file_id
    text_entry = await coordinate_service.save_text_or_coordinates(
        "Ферма",
        "Смотри карту в закрепе канала",
    )
    assert text_entry.content_type == "text"
    assert text_entry.payload_text == "Смотри карту в закрепе канала"
    assert text_entry.file_id is None
    assert text_entry.x is None

    with pytest.raises(InvalidContentError):
        await coordinate_service.save_text_or_coordinates("Ферма", "   ")
    with pytest.raises(InvalidContentError):
        await coordinate_service.save_media("Ферма", content_type="photo", file_id="  ")


async def test_service_upsert_pagination_and_delete(
    coordinate_service: CoordinateService,
) -> None:
    for idx in range(1, 8):
        await coordinate_service.save_word(f"Point{idx}", f"{idx} 64 {-idx}")

    assert await coordinate_service.word_exists("Point1") is True
    updated = await coordinate_service.save_word("Point1", "999 70 -888 Новый спавн")
    assert (updated.x, updated.y, updated.z) == (999, 70, -888)
    assert updated.comment == "Новый спавн"

    page1 = await coordinate_service.list_words(page=1, page_size=5)
    assert page1.total_count == 7
    assert page1.total_pages == 2
    assert len(page1.items) == 5

    page2 = await coordinate_service.list_words(page=2, page_size=5)
    assert page2.page == 2
    assert [item.word for item in page2.items] == ["Point6", "Point7"]

    assert await coordinate_service.delete_word(updated.id) is True
    assert await coordinate_service.delete_word(updated.id) is False
    assert await coordinate_service.find_by_word("Point1") is None


async def test_init_db_migrates_legacy_coordinates_table() -> None:
    engine, session_factory = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    try:
        # Имитируем старую таблицу без content_type / payload_text / file_id
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "CREATE TABLE coordinates ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                    "word VARCHAR(255) NOT NULL UNIQUE, "
                    "x INTEGER NOT NULL, "
                    "y INTEGER NOT NULL, "
                    "z INTEGER NOT NULL, "
                    "comment TEXT)"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO coordinates (word, x, y, z, comment) "
                    "VALUES ('СтарыйСпавн', 100, 64, -50, 'Наследие')"
                )
            )

        await init_db(engine)
        service = CoordinateService(SqlAlchemyCoordinateRepository(session_factory))

        legacy = await service.find_by_word("СтарыйСпавн")
        assert legacy is not None
        assert legacy.content_type == "coordinates"
        assert legacy.format_coords() == "100X 64Y -50Z"
        assert legacy.comment == "Наследие"

        media = await service.save_media("НовыйГайд", content_type="voice", file_id="AwAC123")
        assert media.content_type == "voice"
        assert media.file_id == "AwAC123"
    finally:
        await engine.dispose()
