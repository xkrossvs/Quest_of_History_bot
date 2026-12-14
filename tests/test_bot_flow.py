"""Поведенческие тесты фильтров, CallbackData, FSM и хендлеров бота."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup, ReplyKeyboardRemove, User

from minecraft_bot.bot import texts
from minecraft_bot.bot.filters import IsAdminFilter
from minecraft_bot.bot.handlers.admin import (
    cb_confirm_delete,
    cb_confirm_overwrite,
    cb_list_words,
    cb_start_add_word,
    handle_adding_content,
    handle_adding_word,
    handle_non_text_in_add_flow,
    handle_text_in_dev_menu,
    switch_to_dev_mode,
    switch_to_player_mode,
)
from minecraft_bot.bot.handlers.player import handle_admin_without_mode, handle_word_lookup
from minecraft_bot.bot.handlers.start import cmd_start_admin, cmd_start_player
from minecraft_bot.bot.keyboards import DevMenuCallback, WordDeleteCallback, WordPageCallback
from minecraft_bot.bot.states import AdminMode
from minecraft_bot.repositories import (
    SqlAlchemyCoordinateRepository,
    create_engine_and_sessionmaker,
    init_db,
)
from minecraft_bot.services import CoordinateService


@dataclass(frozen=True)
class FakeFile:
    """Минимальный объект файла Telegram с file_id."""

    file_id: str


@dataclass
class RecordedMessage:
    """In-memory фейк сообщения Telegram для фиксации ответов хендлеров."""

    text: str | None = None
    caption: str | None = None
    from_user: User | None = None
    photo: list[FakeFile] | None = None
    video: FakeFile | None = None
    animation: FakeFile | None = None
    document: FakeFile | None = None
    audio: FakeFile | None = None
    voice: FakeFile | None = None
    video_note: FakeFile | None = None
    sticker: FakeFile | None = None
    answers: list[tuple[str, Any]] = field(default_factory=list)
    sent_messages: list[RecordedMessage] = field(default_factory=list)
    edits: list[tuple[str, Any]] = field(default_factory=list)
    media_answers: list[tuple[str, str, str | None]] = field(default_factory=list)
    deleted: bool = False

    async def answer(self, text: str, reply_markup: Any = None, **_: Any) -> RecordedMessage:
        self.answers.append((text, reply_markup))
        sent = RecordedMessage(text=text)
        self.sent_messages.append(sent)
        return sent

    async def edit_text(self, text: str, reply_markup: Any = None, **_: Any) -> None:
        self.edits.append((text, reply_markup))
        self.text = text

    async def delete(self) -> bool:
        self.deleted = True
        return True

    async def answer_photo(self, photo: str, caption: str | None = None, **_: Any) -> None:
        self.media_answers.append(("photo", photo, caption))

    async def answer_document(self, document: str, caption: str | None = None, **_: Any) -> None:
        self.media_answers.append(("document", document, caption))

    async def answer_sticker(self, sticker: str, **_: Any) -> None:
        self.media_answers.append(("sticker", sticker, None))


@dataclass
class RecordedCallback:
    """In-memory фейк CallbackQuery для тестирования inline-сценариев."""

    from_user: User
    message: RecordedMessage
    answered: bool = False

    async def answer(self, text: str | None = None, **_: Any) -> None:
        self.answered = True


@pytest.fixture(autouse=True)
def recorded_sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Перехватывает asyncio.sleep для мгновенных тестов с проверкой длительности."""
    delays: list[float] = []

    async def _fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", _fake_sleep)
    return delays


@pytest.fixture
async def bot_deps() -> AsyncIterator[tuple[CoordinateService, MemoryStorage, frozenset[int]]]:
    engine, session_factory = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    await init_db(engine)
    repo = SqlAlchemyCoordinateRepository(session_factory)
    service = CoordinateService(repo)
    storage = MemoryStorage()
    admin_ids = frozenset({1001})
    try:
        yield service, storage, admin_ids
    finally:
        await engine.dispose()


def _make_fsm(storage: MemoryStorage, user_id: int) -> FSMContext:
    return FSMContext(
        storage=storage,
        key=StorageKey(bot_id=1, chat_id=user_id, user_id=user_id),
    )


def test_callback_data_respects_telegram_64_byte_limit() -> None:
    samples = [
        DevMenuCallback(action="cancel").pack(),
        WordPageCallback(page=999).pack(),
        WordDeleteCallback(action="ask", entry_id=999999, page=999).pack(),
    ]
    for packed in samples:
        assert len(packed.encode("utf-8")) <= 64

    unpacked = WordDeleteCallback.unpack(samples[2])
    assert unpacked.action == "ask"
    assert unpacked.entry_id == 999999
    assert unpacked.page == 999


async def test_is_admin_filter_checks_user_id() -> None:
    flt = IsAdminFilter()
    admins = frozenset({777})

    admin_msg = RecordedMessage(from_user=User(id=777, is_bot=False, first_name="Admin"))
    player_msg = RecordedMessage(from_user=User(id=888, is_bot=False, first_name="Player"))
    anon_msg = RecordedMessage(from_user=None)

    assert await flt(admin_msg, admins) is True  # type: ignore[arg-type]
    assert await flt(player_msg, admins) is False  # type: ignore[arg-type]
    assert await flt(anon_msg, admins) is False  # type: ignore[arg-type]


async def test_start_and_lookup_for_player_vs_admin(
    bot_deps: tuple[CoordinateService, MemoryStorage, frozenset[int]],
) -> None:
    service, storage, _ = bot_deps
    await service.save_word("Дом", "10 64 -20 Главный дом")

    player_user = User(id=2002, is_bot=False, first_name="Steve")
    player_fsm = _make_fsm(storage, player_user.id)

    start_msg = RecordedMessage(text="/start", from_user=player_user)
    await cmd_start_player(start_msg, player_fsm)  # type: ignore[arg-type]
    assert isinstance(start_msg.answers[0][1], ReplyKeyboardRemove)

    found_msg = RecordedMessage(text="Дом", from_user=player_user)
    await handle_word_lookup(found_msg, service)  # type: ignore[arg-type]
    assert "Дом" not in found_msg.answers[-1][0]
    assert "10X 64Y -20Z" in found_msg.answers[-1][0]
    assert "Главный дом" in found_msg.answers[-1][0]

    wrong_case_msg = RecordedMessage(text="дом", from_user=player_user)
    await handle_word_lookup(wrong_case_msg, service)  # type: ignore[arg-type]
    assert "10X 64Y -20Z" not in wrong_case_msg.answers[-1][0]
    assert "дом" in wrong_case_msg.answers[-1][0]

    admin_user = User(id=1001, is_bot=False, first_name="Alex")
    admin_fsm = _make_fsm(storage, admin_user.id)
    admin_start = RecordedMessage(text="/start", from_user=admin_user)
    await cmd_start_admin(admin_start, admin_fsm)  # type: ignore[arg-type]
    kb = admin_start.answers[0][1]
    assert isinstance(kb, ReplyKeyboardMarkup)
    button_texts = [btn.text for row in kb.keyboard for btn in row]
    assert texts.BTN_DEV_MODE in button_texts
    assert texts.BTN_PLAYER_MODE in button_texts


async def test_admin_mode_switching_add_overwrite_and_delete_flow(
    bot_deps: tuple[CoordinateService, MemoryStorage, frozenset[int]],
) -> None:
    service, storage, _ = bot_deps
    admin_user = User(id=1001, is_bot=False, first_name="Alex")
    fsm = _make_fsm(storage, admin_user.id)

    idle_msg = RecordedMessage(text="Дом", from_user=admin_user)
    await handle_admin_without_mode(idle_msg)  # type: ignore[arg-type]
    assert isinstance(idle_msg.answers[0][1], ReplyKeyboardMarkup)

    await service.save_word("Стартовое", "1 64 1 Спавн")
    dev_msg = RecordedMessage(text=texts.BTN_DEV_MODE, from_user=admin_user)
    await switch_to_dev_mode(dev_msg, fsm, service)  # type: ignore[arg-type]
    assert await fsm.get_state() == AdminMode.dev_menu.state
    assert isinstance(dev_msg.answers[0][1], ReplyKeyboardMarkup)
    dev_list_text, dev_list_kb = dev_msg.answers[1]
    assert isinstance(dev_list_kb, InlineKeyboardMarkup)
    assert "Стартовое" in dev_list_text
    dev_buttons = [btn.text for row in dev_list_kb.inline_keyboard for btn in row]
    assert any("Стартовое" in label for label in dev_buttons)
    assert texts.BTN_ADD_WORD in dev_buttons

    # Пошаговое добавление координат
    cb_msg = RecordedMessage(from_user=admin_user)
    cb_add = RecordedCallback(from_user=admin_user, message=cb_msg)
    await cb_start_add_word(cb_add, fsm)  # type: ignore[arg-type]
    assert cb_add.answered is True
    assert await fsm.get_state() == AdminMode.adding_word.state

    word_msg = RecordedMessage(text="Портал", from_user=admin_user)
    await handle_adding_word(word_msg, fsm, service)  # type: ignore[arg-type]
    assert word_msg.deleted is True
    assert await fsm.get_state() == AdminMode.adding_content.state

    coords_msg = RecordedMessage(text="100 70 -200 Незер", from_user=admin_user)
    await handle_adding_content(coords_msg, fsm, service)  # type: ignore[arg-type]
    assert coords_msg.deleted is True
    assert await fsm.get_state() == AdminMode.dev_menu.state
    saved = await service.find_by_word("Портал")
    assert saved is not None
    assert saved.format_coords() == "100X 70Y -200Z"

    # Повторный ввод существующего слова запрашивает подтверждение перезаписи
    await cb_start_add_word(RecordedCallback(from_user=admin_user, message=cb_msg), fsm)  # type: ignore[arg-type]
    dup_msg = RecordedMessage(text="Портал", from_user=admin_user)
    await handle_adding_word(dup_msg, fsm, service)  # type: ignore[arg-type]
    assert await fsm.get_state() == AdminMode.confirming_overwrite.state

    await cb_confirm_overwrite(RecordedCallback(from_user=admin_user, message=cb_msg), fsm)  # type: ignore[arg-type]
    assert await fsm.get_state() == AdminMode.adding_content.state
    new_coords_msg = RecordedMessage(text="50 64 50 Энд", from_user=admin_user)
    await handle_adding_content(new_coords_msg, fsm, service)  # type: ignore[arg-type]
    updated = await service.find_by_word("Портал")
    assert updated is not None
    assert updated.format_coords() == "50X 64Y 50Z"

    pl_msg = RecordedMessage(text=texts.BTN_PLAYER_MODE, from_user=admin_user)
    await switch_to_player_mode(pl_msg, fsm)  # type: ignore[arg-type]
    assert await fsm.get_state() == AdminMode.player_mode.state
    lookup_msg = RecordedMessage(text="Портал", from_user=admin_user)
    await handle_word_lookup(lookup_msg, service)  # type: ignore[arg-type]
    assert "50X 64Y 50Z" in lookup_msg.answers[-1][0]

    list_cb = RecordedCallback(from_user=admin_user, message=cb_msg)
    await cb_list_words(list_cb, fsm, service)  # type: ignore[arg-type]
    assert "Портал" in cb_msg.edits[-1][0]

    del_cb = RecordedCallback(from_user=admin_user, message=cb_msg)
    await cb_confirm_delete(
        del_cb,  # type: ignore[arg-type]
        WordDeleteCallback(action="yes", entry_id=updated.id, page=1),
        service,
    )
    assert del_cb.answered is True
    assert await service.find_by_word("Портал") is None


async def test_admin_can_save_arbitrary_text_and_media_and_player_receives_it(
    bot_deps: tuple[CoordinateService, MemoryStorage, frozenset[int]],
) -> None:
    service, storage, _ = bot_deps
    admin_user = User(id=1001, is_bot=False, first_name="Alex")
    player_user = User(id=2002, is_bot=False, first_name="Steve")
    fsm = _make_fsm(storage, admin_user.id)

    # 1. Сохраняем произвольный текст
    await fsm.set_state(AdminMode.adding_word)
    await handle_adding_word(
        RecordedMessage(text="Правила", from_user=admin_user),  # type: ignore[arg-type]
        fsm,
        service,
    )
    await handle_adding_content(
        RecordedMessage(text="Не гриферить и помогать новичкам!", from_user=admin_user),  # type: ignore[arg-type]
        fsm,
        service,
    )
    assert await fsm.get_state() == AdminMode.dev_menu.state

    # 2. Сохраняем фото с подписью (берётся самое большое фото photo[-1])
    await fsm.set_state(AdminMode.adding_word)
    await handle_adding_word(
        RecordedMessage(text="Карта", from_user=admin_user),  # type: ignore[arg-type]
        fsm,
        service,
    )
    photo_msg = RecordedMessage(
        from_user=admin_user,
        photo=[FakeFile("small_id"), FakeFile("large_photo_id")],
        caption="План города",
    )
    await handle_adding_content(photo_msg, fsm, service)  # type: ignore[arg-type]
    assert await fsm.get_state() == AdminMode.dev_menu.state

    # 3. Неподдерживаемое сообщение оставляет состояние adding_content
    await fsm.set_state(AdminMode.adding_word)
    await handle_adding_word(
        RecordedMessage(text="Стикер", from_user=admin_user),  # type: ignore[arg-type]
        fsm,
        service,
    )
    unsupported_msg = RecordedMessage(from_user=admin_user)
    await handle_adding_content(unsupported_msg, fsm, service)  # type: ignore[arg-type]
    assert await fsm.get_state() == AdminMode.adding_content.state
    assert len(unsupported_msg.answers) == 1

    # Теперь отправим стикер
    await handle_adding_content(
        RecordedMessage(from_user=admin_user, sticker=FakeFile("sticker_123")),  # type: ignore[arg-type]
        fsm,
        service,
    )
    assert await fsm.get_state() == AdminMode.dev_menu.state

    # 4. Игрок получает текст, фото (с подписью и без) и стикер без повторения загаданного слова
    await service.save_media("Скрин", content_type="photo", file_id="plain_photo_id")

    text_lookup = RecordedMessage(text="Правила", from_user=player_user)
    await handle_word_lookup(text_lookup, service)  # type: ignore[arg-type]
    assert "Правила" not in text_lookup.answers[-1][0]
    assert "Не гриферить и помогать новичкам!" in text_lookup.answers[-1][0]

    photo_lookup = RecordedMessage(text="Карта", from_user=player_user)
    await handle_word_lookup(photo_lookup, service)  # type: ignore[arg-type]
    assert len(photo_lookup.media_answers) == 1
    kind, file_id, caption = photo_lookup.media_answers[0]
    assert kind == "photo"
    assert file_id == "large_photo_id"
    assert caption is not None
    assert "Карта" not in caption
    assert "План города" in caption

    plain_photo_lookup = RecordedMessage(text="Скрин", from_user=player_user)
    await handle_word_lookup(plain_photo_lookup, service)  # type: ignore[arg-type]
    assert plain_photo_lookup.media_answers == [("photo", "plain_photo_id", None)]

    sticker_lookup = RecordedMessage(text="Стикер", from_user=player_user)
    await handle_word_lookup(sticker_lookup, service)  # type: ignore[arg-type]
    assert sticker_lookup.media_answers == [("sticker", "sticker_123", None)]


async def test_lookup_plays_two_second_ellipsis_animation(
    bot_deps: tuple[CoordinateService, MemoryStorage, frozenset[int]],
    recorded_sleeps: list[float],
) -> None:
    service, _, _ = bot_deps
    await service.save_text_or_coordinates("Тайник", "Под водопадом")
    player_user = User(id=2002, is_bot=False, first_name="Steve")

    found_msg = RecordedMessage(text="Тайник", from_user=player_user)
    await handle_word_lookup(found_msg, service)  # type: ignore[arg-type]

    assert len(recorded_sleeps) == 3
    assert sum(recorded_sleeps) == pytest.approx(2.0)
    assert found_msg.answers[0] == (".", None)
    status_msg = found_msg.sent_messages[0]
    assert status_msg.edits == [("..", None), ("...", None)]
    assert status_msg.deleted is True
    assert found_msg.answers[-1] == ("Под водопадом", None)

    recorded_sleeps.clear()
    miss_msg = RecordedMessage(text="НетТакого", from_user=player_user)
    await handle_word_lookup(miss_msg, service)  # type: ignore[arg-type]

    assert len(recorded_sleeps) == 3
    assert sum(recorded_sleeps) == pytest.approx(2.0)
    assert miss_msg.sent_messages[0].edits == [("..", None), ("...", None)]
    assert miss_msg.sent_messages[0].deleted is True
    assert "НетТакого" in miss_msg.answers[-1][0]


async def test_dev_mode_deletes_typed_word_messages(
    bot_deps: tuple[CoordinateService, MemoryStorage, frozenset[int]],
) -> None:
    service, storage, _ = bot_deps
    admin_user = User(id=1001, is_bot=False, first_name="Alex")
    fsm = _make_fsm(storage, admin_user.id)

    @dataclass
    class FakeChat:
        id: int = 555

    @dataclass
    class FakeBot:
        edited: list[tuple[int, int, str]] = field(default_factory=list)

        async def edit_message_text(
            self,
            chat_id: int,
            message_id: int,
            text: str,
            **_: Any,
        ) -> None:
            self.edited.append((chat_id, message_id, text))

    fake_bot = FakeBot()

    @dataclass
    class PromptMessage(RecordedMessage):
        message_id: int = 42
        chat: FakeChat = field(default_factory=FakeChat)
        bot: FakeBot = field(default_factory=lambda: fake_bot)

    prompt_msg = PromptMessage(from_user=admin_user)
    await cb_start_add_word(
        RecordedCallback(from_user=admin_user, message=prompt_msg),  # type: ignore[arg-type]
        fsm,
    )

    typed_word = PromptMessage(text="СекретноеСлово", from_user=admin_user)
    await handle_adding_word(typed_word, fsm, service)  # type: ignore[arg-type]
    assert typed_word.deleted is True
    assert typed_word.answers == []
    assert len(fake_bot.edited) == 1
    assert fake_bot.edited[0][:2] == (555, 42)
    assert await fsm.get_state() == AdminMode.adding_content.state

    typed_content = PromptMessage(text="Секретный ответ", from_user=admin_user)
    await handle_adding_content(typed_content, fsm, service)  # type: ignore[arg-type]
    assert typed_content.deleted is True
    assert typed_content.answers == []
    assert len(fake_bot.edited) == 2
    assert fake_bot.edited[1][:2] == (555, 42)
    assert await fsm.get_state() == AdminMode.dev_menu.state
    saved = await service.find_by_word("СекретноеСлово")
    assert saved is not None
    assert saved.payload_text == "Секретный ответ"

    await fsm.set_state(AdminMode.adding_word)
    non_text_word = PromptMessage(from_user=admin_user, sticker=FakeFile("st_1"))
    await handle_non_text_in_add_flow(non_text_word, fsm)  # type: ignore[arg-type]
    assert non_text_word.deleted is True

    await fsm.set_state(AdminMode.dev_menu)
    stray_text = RecordedMessage(text="СлучайноеСлово", from_user=admin_user)
    await handle_text_in_dev_menu(stray_text)  # type: ignore[arg-type]
    assert stray_text.deleted is True
