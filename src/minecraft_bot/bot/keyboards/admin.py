"""Reply- и Inline-клавиатуры, а также типизированные CallbackData для админа."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from minecraft_bot.bot import texts
from minecraft_bot.models import PageResult


class DevMenuCallback(CallbackData, prefix="dm"):
    """Действия главного меню разработчика и диалогов ввода."""

    action: str  # list | add | cancel | ow_yes | menu


class WordPageCallback(CallbackData, prefix="wp"):
    """Навигация по страницам списка слов."""

    page: int


class WordDeleteCallback(CallbackData, prefix="wd"):
    """Запрос и подтверждение удаления слова."""

    action: str  # ask | yes
    entry_id: int
    page: int


def admin_start_reply_kb() -> ReplyKeyboardMarkup:
    """Reply-клавиатура при /start для админа с выбором из двух режимов."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=texts.BTN_DEV_MODE),
                KeyboardButton(text=texts.BTN_PLAYER_MODE),
            ]
        ],
        resize_keyboard=True,
    )


def switch_to_player_reply_kb() -> ReplyKeyboardMarkup:
    """Reply-клавиатура в режиме разработчика для быстрого перехода в режим игрока."""
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=texts.BTN_PLAYER_MODE)]],
        resize_keyboard=True,
    )


def switch_to_dev_reply_kb() -> ReplyKeyboardMarkup:
    """Reply-клавиатура в режиме игрока для быстрого возврата в режим разработчика."""
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=texts.BTN_DEV_MODE)]],
        resize_keyboard=True,
    )


def dev_menu_inline_kb() -> InlineKeyboardMarkup:
    """Inline-меню режима разработчика."""
    builder = InlineKeyboardBuilder()
    builder.button(text=texts.BTN_LIST_WORDS, callback_data=DevMenuCallback(action="list"))
    builder.button(text=texts.BTN_ADD_WORD, callback_data=DevMenuCallback(action="add"))
    builder.adjust(2)
    return builder.as_markup()


def cancel_inline_kb() -> InlineKeyboardMarkup:
    """Inline-кнопка отмены текущего ввода."""
    builder = InlineKeyboardBuilder()
    builder.button(text=texts.BTN_CANCEL, callback_data=DevMenuCallback(action="cancel"))
    return builder.as_markup()


def overwrite_confirm_inline_kb() -> InlineKeyboardMarkup:
    """Inline-кнопки подтверждения перезаписи существующего слова."""
    builder = InlineKeyboardBuilder()
    builder.button(text=texts.BTN_OVERWRITE_YES, callback_data=DevMenuCallback(action="ow_yes"))
    builder.button(text=texts.BTN_CANCEL, callback_data=DevMenuCallback(action="cancel"))
    builder.adjust(2)
    return builder.as_markup()


def words_list_inline_kb(page_result: PageResult) -> InlineKeyboardMarkup:
    """Inline-клавиатура списка слов: кнопки удаления, пагинация и возврат."""
    builder = InlineKeyboardBuilder()

    for entry in page_result.items:
        label = entry.word if len(entry.word) <= 24 else f"{entry.word[:21]}..."
        builder.row(
            InlineKeyboardButton(
                text=f"🗑 {label}",
                callback_data=WordDeleteCallback(
                    action="ask",
                    entry_id=entry.id,
                    page=page_result.page,
                ).pack(),
            )
        )

    if page_result.total_pages > 1:
        nav_buttons: list[InlineKeyboardButton] = []
        if page_result.page > 1:
            nav_buttons.append(
                InlineKeyboardButton(
                    text="⬅️",
                    callback_data=WordPageCallback(page=page_result.page - 1).pack(),
                )
            )
        nav_buttons.append(
            InlineKeyboardButton(
                text=f"{page_result.page}/{page_result.total_pages}",
                callback_data=WordPageCallback(page=page_result.page).pack(),
            )
        )
        if page_result.page < page_result.total_pages:
            nav_buttons.append(
                InlineKeyboardButton(
                    text="➡️",
                    callback_data=WordPageCallback(page=page_result.page + 1).pack(),
                )
            )
        builder.row(*nav_buttons)

    builder.row(
        InlineKeyboardButton(
            text=texts.BTN_ADD_WORD,
            callback_data=DevMenuCallback(action="add").pack(),
        ),
        InlineKeyboardButton(
            text=texts.BTN_BACK_TO_MENU,
            callback_data=DevMenuCallback(action="menu").pack(),
        ),
    )
    return builder.as_markup()


def delete_confirm_inline_kb(entry_id: int, page: int) -> InlineKeyboardMarkup:
    """Inline-кнопки подтверждения удаления записи."""
    builder = InlineKeyboardBuilder()
    builder.button(
        text=texts.BTN_DELETE_YES,
        callback_data=WordDeleteCallback(action="yes", entry_id=entry_id, page=page),
    )
    builder.button(
        text=texts.BTN_BACK_TO_LIST,
        callback_data=WordPageCallback(page=page),
    )
    builder.adjust(2)
    return builder.as_markup()
