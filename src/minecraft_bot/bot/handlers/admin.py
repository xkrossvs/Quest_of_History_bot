"""Хендлеры режима разработчика и переключения режимов администратора."""

from __future__ import annotations

from contextlib import suppress

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InaccessibleMessage, InlineKeyboardMarkup, Message

from minecraft_bot.bot import texts
from minecraft_bot.bot.filters import IsAdminFilter
from minecraft_bot.bot.keyboards import (
    DevMenuCallback,
    WordDeleteCallback,
    WordPageCallback,
    cancel_inline_kb,
    delete_confirm_inline_kb,
    dev_menu_inline_kb,
    overwrite_confirm_inline_kb,
    switch_to_dev_reply_kb,
    switch_to_player_reply_kb,
    words_list_inline_kb,
)
from minecraft_bot.bot.states import AdminMode
from minecraft_bot.models import ContentType
from minecraft_bot.services import (
    CoordinateService,
    InvalidContentError,
    InvalidWordError,
    validate_word,
)

router = Router(name="admin")
router.message.filter(IsAdminFilter())
router.callback_query.filter(IsAdminFilter())

_PAGE_SIZE = 5


async def _edit_callback_message(
    callback: CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    """Безопасно редактирует сообщение, связанное с callback-запросом."""
    msg = callback.message
    if msg is not None and not isinstance(msg, InaccessibleMessage):
        await msg.edit_text(text, reply_markup=reply_markup)


async def _safe_delete_message(message: Message) -> None:
    """Удаляет сообщение пользователя, чтобы не засорять чат."""
    with suppress(TelegramBadRequest):
        await message.delete()


async def _send_or_edit_prompt(
    message: Message,
    state: FSMContext,
    text: str,
    reply_markup: InlineKeyboardMarkup,
) -> None:
    """Обновляет текущее окно подсказки или отправляет новое, если редактирование недоступно."""
    data = await state.get_data()
    prompt_msg_id = data.get("prompt_msg_id")
    bot = getattr(message, "bot", None)
    chat = getattr(message, "chat", None)
    if isinstance(prompt_msg_id, int) and bot is not None and chat is not None:
        try:
            await bot.edit_message_text(
                chat_id=chat.id,
                message_id=prompt_msg_id,
                text=text,
                reply_markup=reply_markup,
            )
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return

    sent = await message.answer(text, reply_markup=reply_markup)
    sent_id = getattr(sent, "message_id", None)
    if isinstance(sent_id, int):
        await state.update_data(prompt_msg_id=sent_id)


async def _open_dev_words_list(
    message: Message,
    state: FSMContext,
    coordinate_service: CoordinateService,
) -> None:
    """Переводит админа в режим разработчика и сразу открывает список слов."""
    await state.set_state(AdminMode.dev_menu)
    await state.update_data(pending_word=None, prompt_msg_id=None)
    await message.answer(
        texts.DEV_MODE_ACTIVATED_TEXT,
        reply_markup=switch_to_player_reply_kb(),
    )
    page_result = await coordinate_service.list_words(page=1, page_size=_PAGE_SIZE)
    await message.answer(
        texts.format_words_page(page_result),
        reply_markup=words_list_inline_kb(page_result),
    )


def _extract_media(message: Message) -> tuple[ContentType, str, str | None] | None:
    """Извлекает тип медиа, file_id и подпись из входящего сообщения Telegram."""
    if message.photo:
        return ("photo", message.photo[-1].file_id, message.caption)
    if message.video is not None:
        return ("video", message.video.file_id, message.caption)
    if message.animation is not None:
        return ("animation", message.animation.file_id, message.caption)
    if message.document is not None:
        return ("document", message.document.file_id, message.caption)
    if message.audio is not None:
        return ("audio", message.audio.file_id, message.caption)
    if message.voice is not None:
        return ("voice", message.voice.file_id, message.caption)
    if message.video_note is not None:
        return ("video_note", message.video_note.file_id, None)
    if message.sticker is not None:
        return ("sticker", message.sticker.file_id, None)
    return None


@router.message(F.text == texts.BTN_DEV_MODE)
async def switch_to_dev_mode(
    message: Message,
    state: FSMContext,
    coordinate_service: CoordinateService,
) -> None:
    """Переключает администратора в режим разработчика и сразу открывает список слов."""
    await _open_dev_words_list(message, state, coordinate_service)


@router.message(F.text == texts.BTN_PLAYER_MODE)
async def switch_to_player_mode(message: Message, state: FSMContext) -> None:
    """Переключает администратора в режим обычного игрока."""
    await state.set_state(AdminMode.player_mode)
    await state.update_data(pending_word=None, prompt_msg_id=None)
    await message.answer(
        texts.ENTER_PLAYER_MODE_TEXT,
        reply_markup=switch_to_dev_reply_kb(),
    )


@router.callback_query(DevMenuCallback.filter(F.action == "menu"))
async def cb_dev_menu(callback: CallbackQuery, state: FSMContext) -> None:
    """Возвращает в главное Inline-меню режима разработчика."""
    await state.set_state(AdminMode.dev_menu)
    await state.update_data(pending_word=None, prompt_msg_id=None)
    await _edit_callback_message(callback, texts.DEV_MENU_TEXT, dev_menu_inline_kb())
    await callback.answer()


@router.callback_query(DevMenuCallback.filter(F.action == "list"))
async def cb_list_words(
    callback: CallbackQuery,
    state: FSMContext,
    coordinate_service: CoordinateService,
) -> None:
    """Показывает первую страницу списка сохранённых слов."""
    await state.set_state(AdminMode.dev_menu)
    page_result = await coordinate_service.list_words(page=1, page_size=_PAGE_SIZE)
    await _edit_callback_message(
        callback,
        texts.format_words_page(page_result),
        words_list_inline_kb(page_result),
    )
    await callback.answer()


@router.callback_query(WordPageCallback.filter())
async def cb_words_page(
    callback: CallbackQuery,
    callback_data: WordPageCallback,
    coordinate_service: CoordinateService,
) -> None:
    """Переключает страницу в списке слов."""
    page_result = await coordinate_service.list_words(
        page=callback_data.page,
        page_size=_PAGE_SIZE,
    )
    await _edit_callback_message(
        callback,
        texts.format_words_page(page_result),
        words_list_inline_kb(page_result),
    )
    await callback.answer()


@router.callback_query(DevMenuCallback.filter(F.action == "add"))
async def cb_start_add_word(callback: CallbackQuery, state: FSMContext) -> None:
    """Запускает пошаговое добавление нового слова."""
    msg = callback.message
    prompt_msg_id = (
        getattr(msg, "message_id", None)
        if msg is not None and not isinstance(msg, InaccessibleMessage)
        else None
    )
    await state.set_state(AdminMode.adding_word)
    await state.update_data(pending_word=None, prompt_msg_id=prompt_msg_id)
    await _edit_callback_message(callback, texts.ASK_WORD_TEXT, cancel_inline_kb())
    await callback.answer()


@router.callback_query(DevMenuCallback.filter(F.action == "cancel"))
async def cb_cancel_input(callback: CallbackQuery, state: FSMContext) -> None:
    """Отменяет текущий шаг ввода и возвращает в меню разработчика."""
    await state.set_state(AdminMode.dev_menu)
    await state.update_data(pending_word=None, prompt_msg_id=None)
    await _edit_callback_message(
        callback,
        f"{texts.ACTION_CANCELLED_TEXT}\n\n{texts.DEV_MENU_TEXT}",
        dev_menu_inline_kb(),
    )
    await callback.answer()


@router.callback_query(
    StateFilter(AdminMode.confirming_overwrite),
    DevMenuCallback.filter(F.action == "ow_yes"),
)
async def cb_confirm_overwrite(callback: CallbackQuery, state: FSMContext) -> None:
    """Подтверждает перезапись существующего слова и запрашивает новое содержимое."""
    await state.set_state(AdminMode.adding_content)
    await _edit_callback_message(callback, texts.ASK_CONTENT_TEXT, cancel_inline_kb())
    await callback.answer()


@router.callback_query(WordDeleteCallback.filter(F.action == "ask"))
async def cb_ask_delete(
    callback: CallbackQuery,
    callback_data: WordDeleteCallback,
    coordinate_service: CoordinateService,
) -> None:
    """Запрашивает подтверждение перед удалением слова."""
    entry = await coordinate_service.get_by_id(callback_data.entry_id)
    if entry is None:
        page_result = await coordinate_service.list_words(
            page=callback_data.page,
            page_size=_PAGE_SIZE,
        )
        await _edit_callback_message(
            callback,
            f"{texts.format_word_deleted()}\n\n{texts.format_words_page(page_result)}",
            words_list_inline_kb(page_result),
        )
        await callback.answer()
        return

    await _edit_callback_message(
        callback,
        texts.format_delete_confirm(entry),
        delete_confirm_inline_kb(entry.id, callback_data.page),
    )
    await callback.answer()


@router.callback_query(WordDeleteCallback.filter(F.action == "yes"))
async def cb_confirm_delete(
    callback: CallbackQuery,
    callback_data: WordDeleteCallback,
    coordinate_service: CoordinateService,
) -> None:
    """Удаляет запись и возвращает обновлённый список слов."""
    entry = await coordinate_service.get_by_id(callback_data.entry_id)
    deleted_word = entry.word if entry is not None else None
    await coordinate_service.delete_word(callback_data.entry_id)

    page_result = await coordinate_service.list_words(
        page=callback_data.page,
        page_size=_PAGE_SIZE,
    )
    notice = texts.format_word_deleted(deleted_word)
    await _edit_callback_message(
        callback,
        f"{notice}\n\n{texts.format_words_page(page_result)}",
        words_list_inline_kb(page_result),
    )
    await callback.answer()


@router.message(StateFilter(AdminMode.adding_word), F.text)
async def handle_adding_word(
    message: Message,
    state: FSMContext,
    coordinate_service: CoordinateService,
) -> None:
    """Принимает слово от разработчика, удаляет его сообщение и проверяет дубликаты."""
    raw_word = message.text or ""
    await _safe_delete_message(message)
    try:
        word = validate_word(raw_word)
    except InvalidWordError as exc:
        await _send_or_edit_prompt(message, state, f"⚠️ {exc}", cancel_inline_kb())
        return

    await state.update_data(pending_word=word)
    if await coordinate_service.word_exists(word):
        await state.set_state(AdminMode.confirming_overwrite)
        await _send_or_edit_prompt(
            message,
            state,
            texts.format_overwrite_prompt(word),
            overwrite_confirm_inline_kb(),
        )
        return

    await state.set_state(AdminMode.adding_content)
    await _send_or_edit_prompt(message, state, texts.ASK_CONTENT_TEXT, cancel_inline_kb())


@router.message(StateFilter(AdminMode.adding_content))
async def handle_adding_content(
    message: Message,
    state: FSMContext,
    coordinate_service: CoordinateService,
) -> None:
    """Принимает любой контент, удаляет сообщение с ответом и сохраняет запись."""
    data = await state.get_data()
    pending_word = data.get("pending_word")
    if not isinstance(pending_word, str) or not pending_word:
        await _safe_delete_message(message)
        await state.set_state(AdminMode.adding_word)
        await _send_or_edit_prompt(message, state, texts.ASK_WORD_TEXT, cancel_inline_kb())
        return

    try:
        if message.text is not None:
            entry = await coordinate_service.save_text_or_coordinates(pending_word, message.text)
        else:
            media = _extract_media(message)
            if media is None:
                await _safe_delete_message(message)
                await _send_or_edit_prompt(
                    message,
                    state,
                    texts.UNSUPPORTED_CONTENT_TEXT,
                    cancel_inline_kb(),
                )
                return
            content_type, file_id, caption = media
            entry = await coordinate_service.save_media(
                pending_word,
                content_type=content_type,
                file_id=file_id,
                caption=caption,
            )
    except (InvalidWordError, InvalidContentError) as exc:
        await _safe_delete_message(message)
        await _send_or_edit_prompt(message, state, f"⚠️ {exc}", cancel_inline_kb())
        return

    await _safe_delete_message(message)
    await state.set_state(AdminMode.dev_menu)
    await _send_or_edit_prompt(
        message,
        state,
        f"{texts.format_word_saved(entry)}\n\n{texts.DEV_MENU_TEXT}",
        dev_menu_inline_kb(),
    )
    await state.update_data(pending_word=None, prompt_msg_id=None)


@router.message(StateFilter(AdminMode.adding_word))
async def handle_non_text_in_add_flow(message: Message, state: FSMContext) -> None:
    """Удаляет не-текстовое сообщение и подсказывает отправить кодовое слово."""
    await _safe_delete_message(message)
    await _send_or_edit_prompt(message, state, texts.DEV_INVALID_INPUT_HINT, cancel_inline_kb())


@router.message(StateFilter(AdminMode.dev_menu, AdminMode.confirming_overwrite))
async def handle_text_in_dev_menu(message: Message) -> None:
    """Удаляет лишнее сообщение и напоминает использовать кнопки меню разработчика."""
    await _safe_delete_message(message)
    await message.answer(texts.DEV_MENU_TEXT, reply_markup=dev_menu_inline_kb())
