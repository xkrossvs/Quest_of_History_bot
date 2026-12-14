"""Тексты интерфейса бота и безопасное HTML-форматирование."""

from __future__ import annotations

import html

from minecraft_bot.models import CoordinateEntry, PageResult

# Названия кнопок Reply-клавиатуры
BTN_DEV_MODE = "🛠 Режим разработчика"
BTN_PLAYER_MODE = "🎮 Режим игрока"

# Названия кнопок Inline-клавиатуры
BTN_LIST_WORDS = "📋 Список слов"
BTN_ADD_WORD = "➕ Добавить слово"
BTN_CANCEL = "❌ Отмена"
BTN_OVERWRITE_YES = "✅ Перезаписать"
BTN_DELETE_YES = "✅ Да, удалить"
BTN_BACK_TO_LIST = "⬅️ К списку"
BTN_BACK_TO_MENU = "🏠 В меню"

_MEDIA_LABELS: dict[str, str] = {
    "photo": "🖼 Фото",
    "video": "🎬 Видео",
    "animation": "🎞 GIF",
    "document": "📄 Файл",
    "audio": "🎵 Аудио",
    "voice": "🎤 Голосовое",
    "video_note": "⚪ Кружок",
    "sticker": "🧩 Стикер",
}

# Сообщения приветствия и выбора режима
PLAYER_WELCOME = (
    "👋 Привет! Я бот с базой знаний и координат по Minecraft.\n"
    "Напиши кодовое слово в чат, и я пришлю всё, что за ним закреплено."
)

ADMIN_START_PROMPT = (
    "👋 Привет, администратор!\n"
    "Выбери режим работы с помощью кнопок ниже:\n"
    "• <b>Режим разработчика</b> — просмотр, добавление и удаление слов.\n"
    "• <b>Режим игрока</b> — обычный поиск ответа по слову."
)

ADMIN_CHOOSE_MODE_HINT = (
    "Сначала выбери режим работы с помощью кнопок внизу экрана (или нажми /start)."
)

ENTER_PLAYER_MODE_TEXT = (
    "🎮 Вы перешли в <b>режим игрока</b>.\n"
    "Отправляйте слова в чат для проверки ответа. "
    "Чтобы вернуться в админку, нажмите кнопку внизу экрана."
)

DEV_MODE_ACTIVATED_TEXT = "Режим разработчика активирован."

DEV_MENU_TEXT = (
    "🛠 <b>Режим разработчика</b>\n"
    "Здесь можно просматривать список сохранённых слов, привязывать к ним "
    "координаты, любой текст или медиа, а также удалять неактуальное."
)

# Сообщения поиска
WORD_NOT_FOUND_TEMPLATE = (
    "❌ Извините, слово <code>{word}</code> не найдено в базе.\n"
    "Проверьте написание и регистр букв (большие и маленькие буквы различаются)."
)

NON_TEXT_MESSAGE_HINT = "Пожалуйста, отправьте текстовое слово для поиска."

# Сообщения сценариев разработчика
ASK_WORD_TEXT = (
    "✏️ Введите кодовое слово "
    "(учитывается регистр, например <code>База</code> или <code>End</code>):"
)

ASK_CONTENT_TEXT = (
    "📦 Отправьте всё, что хотите привязать к этому слову:\n"
    "• координаты <b>X Y Z</b> и комментарий (пример: <code>120 64 -340 Незер</code>),\n"
    "• любой текст или ссылку,\n"
    "• фото, видео, GIF, голосовое, кружок, аудио, файл или стикер."
)

UNSUPPORTED_CONTENT_TEXT = (
    "⚠️ Этот тип сообщения пока не поддерживается.\n"
    "Отправьте текст, координаты, фото, видео, GIF, голосовое, кружок, аудио, файл или стикер "
    "— либо нажмите «Отмена»."
)

ACTION_CANCELLED_TEXT = "Действие отменено."
DEV_INVALID_INPUT_HINT = "Пожалуйста, отправьте текстовое слово или нажмите «Отмена»."

UNEXPECTED_ERROR_TEXT = "⚠️ Произошла непредвиденная ошибка. Попробуйте чуть позже."
THROTTLE_WARNING_TEXT = "⏳ Слишком много сообщений подряд. Подождите секунду."


def _shorten(text: str, limit: int = 40) -> str:
    single_line = " ".join(text.split())
    if len(single_line) <= limit:
        return single_line
    return f"{single_line[: limit - 3]}..."


def format_entry_preview(entry: CoordinateEntry) -> str:
    """Короткое представление содержимого записи для списков и подтверждений."""
    if entry.content_type == "coordinates":
        coords = html.escape(entry.format_coords())
        preview = f"<code>{coords}</code>"
        if entry.comment:
            preview += f" <i>({html.escape(entry.comment)})</i>"
        return preview

    if entry.content_type == "text":
        return f"📝 {html.escape(_shorten(entry.payload_text or ''))}"

    label = _MEDIA_LABELS.get(entry.content_type, "📦 Контент")
    if entry.payload_text:
        return f"{label}: {html.escape(_shorten(entry.payload_text))}"
    return label


def format_word_found(entry: CoordinateEntry) -> str:
    """Форматирует текстовый или координатный ответ игроку без повтора кодового слова."""
    if entry.content_type == "coordinates":
        coords = html.escape(entry.format_coords())
        lines = [f"📍 <code>{coords}</code>"]
        if entry.comment:
            lines.append(html.escape(entry.comment))
        return "\n".join(lines)

    body = html.escape(entry.payload_text or "")
    if not body:
        return _MEDIA_LABELS.get(entry.content_type, "📦 Контент")
    return body


def format_media_caption(entry: CoordinateEntry) -> str | None:
    """Форматирует подпись для медиа-ответа (с учётом лимита Telegram 1024 символа)."""
    if not entry.payload_text:
        return None
    raw_caption = entry.payload_text
    if len(raw_caption) > 850:
        raw_caption = f"{raw_caption[:847]}..."
    return html.escape(raw_caption)


def format_word_not_found(word: str) -> str:
    """Форматирует сообщение об отсутствии слова в базе."""
    return WORD_NOT_FOUND_TEMPLATE.format(word=html.escape(word.strip()))


def format_overwrite_prompt(word: str) -> str:
    """Форматирует предупреждение о дубликате слова."""
    safe_word = html.escape(word)
    return (
        f"⚠️ Слово <code>{safe_word}</code> уже есть в базе данных.\n"
        "Хотите перезаписать его содержимое?"
    )


def format_word_saved(entry: CoordinateEntry) -> str:
    """Форматирует подтверждение успешного сохранения слова."""
    safe_word = html.escape(entry.word)
    preview = format_entry_preview(entry)
    return f"✅ Слово <code>{safe_word}</code> сохранено!\nСодержимое: {preview}"


def format_words_page(page_result: PageResult) -> str:
    """Форматирует страницу со списком слов и их содержимого для разработчика."""
    if page_result.total_count == 0:
        return (
            "📋 <b>Список слов</b>\n\n"
            "База пока пуста. Нажмите «➕ Добавить слово», чтобы создать первую запись."
        )

    header = (
        f"📋 <b>Список слов</b> (всего: {page_result.total_count}, "
        f"стр. {page_result.page}/{page_result.total_pages})\n"
    )
    rows: list[str] = []
    start_num = (page_result.page - 1) * 5 + 1
    for idx, entry in enumerate(page_result.items, start=start_num):
        safe_word = html.escape(entry.word)
        preview = format_entry_preview(entry)
        rows.append(f"{idx}. <code>{safe_word}</code> — {preview}")

    return header + "\n" + "\n".join(rows)


def format_delete_confirm(entry: CoordinateEntry) -> str:
    """Форматирует запрос подтверждения удаления записи."""
    safe_word = html.escape(entry.word)
    preview = format_entry_preview(entry)
    return f"🗑 Вы уверены, что хотите удалить слово <code>{safe_word}</code> ({preview})?"


def format_word_deleted(word: str | None = None) -> str:
    """Форматирует сообщение об удалении записи."""
    if word:
        return f"🗑 Слово <code>{html.escape(word)}</code> удалено."
    return "🗑 Запись уже удалена или не найдена."
