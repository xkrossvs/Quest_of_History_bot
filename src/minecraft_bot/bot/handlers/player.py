"""Обработчики поиска контента для обычных игроков и админов в режиме игрока."""

from __future__ import annotations

import asyncio
from contextlib import suppress

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.types import Message

from minecraft_bot.bot import texts
from minecraft_bot.bot.filters import IsAdminFilter
from minecraft_bot.bot.keyboards import admin_start_reply_kb
from minecraft_bot.bot.states import AdminMode
from minecraft_bot.models import CoordinateEntry
from minecraft_bot.services import CoordinateService

router = Router(name="player")

_THINKING_FRAMES: tuple[str, ...] = (".", "..", "...")
_THINKING_DURATION_SECONDS = 2.0


async def _play_thinking_animation(
    message: Message,
    duration_seconds: float = _THINKING_DURATION_SECONDS,
) -> None:
    """Показывает 2-секундную анимацию многоточия перед отправкой ответа."""
    step_delay = duration_seconds / len(_THINKING_FRAMES)
    status_msg = await message.answer(_THINKING_FRAMES[0])
    try:
        await asyncio.sleep(step_delay)
        for frame in _THINKING_FRAMES[1:]:
            with suppress(TelegramBadRequest):
                await status_msg.edit_text(frame)
            await asyncio.sleep(step_delay)
    finally:
        with suppress(TelegramBadRequest):
            await status_msg.delete()


async def _send_entry(message: Message, entry: CoordinateEntry) -> None:
    """Отправляет сохранённый ответ в том виде, в котором его добавил разработчик."""
    if entry.content_type in {"coordinates", "text"} or entry.file_id is None:
        await message.answer(texts.format_word_found(entry))
        return

    caption = texts.format_media_caption(entry)
    file_id = entry.file_id
    media_senders = {
        "photo": lambda: message.answer_photo(file_id, caption=caption),
        "video": lambda: message.answer_video(file_id, caption=caption),
        "animation": lambda: message.answer_animation(file_id, caption=caption),
        "document": lambda: message.answer_document(file_id, caption=caption),
        "audio": lambda: message.answer_audio(file_id, caption=caption),
        "voice": lambda: message.answer_voice(file_id, caption=caption),
        "video_note": lambda: message.answer_video_note(file_id),
        "sticker": lambda: message.answer_sticker(file_id),
    }
    sender = media_senders.get(entry.content_type)
    if sender is not None:
        await sender()
    else:
        await message.answer(texts.format_word_found(entry))


@router.message(IsAdminFilter(), StateFilter(None))
async def handle_admin_without_mode(message: Message) -> None:
    """Если админ ещё не выбрал режим после /start, напоминает нажать кнопку."""
    await message.answer(
        texts.ADMIN_CHOOSE_MODE_HINT,
        reply_markup=admin_start_reply_kb(),
    )


@router.message(IsAdminFilter(), StateFilter(AdminMode.player_mode), F.text)
@router.message(~IsAdminFilter(), F.text)
async def handle_word_lookup(
    message: Message,
    coordinate_service: CoordinateService,
) -> None:
    """Ищет введённое слово в базе (с учётом регистра) и отправляет привязанный контент."""
    raw_text = message.text or ""
    entry = await coordinate_service.find_by_word(raw_text)
    await _play_thinking_animation(message)
    if entry is None:
        await message.answer(texts.format_word_not_found(raw_text))
        return
    await _send_entry(message, entry)


@router.message(IsAdminFilter(), StateFilter(AdminMode.player_mode))
@router.message(~IsAdminFilter())
async def handle_non_text_lookup(message: Message) -> None:
    """Обрабатывает не-текстовые сообщения в режиме игрока."""
    await message.answer(texts.NON_TEXT_MESSAGE_HINT)
