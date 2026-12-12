---
name: telegram-bot-standards
description: >-
  Use this skill whenever designing, writing, refactoring, reviewing, or testing
  Python and aiogram 3 code in the Minecraft Telegram bot project. Ensures strict
  adherence to the project's Technical Bible, clean architecture, typing, and
  anti-test-theater rules.
---

# Стандарты разработки Telegram-бота (aiogram 3)

## Обязательный порядок работы

1. **Перед проектированием и правками кода** сверься с Технической Библией проекта:
   [docs/technical-bible.md](../../../docs/technical-bible.md).
2. **Соблюдай разделение слоёв**:
   - В `src/minecraft_bot/bot/handlers/` — только тонкий слой Telegram.
   - Вся бизнес-логика — в `src/minecraft_bot/services/` (без зависимостей от `aiogram`).
   - Внешние клиенты (Minecraft / HTTP) — в `src/minecraft_bot/integrations/`.
3. **Пиши честные поведенческие тесты**:
   - Проверяй реальную логику и граничные случаи, используя настоящие объекты или in-memory фейки.
   - Не привязывайся к точным длинным формулировкам UI-текста и не тестируй собственные моки.
4. **Проверка перед завершением значимой правки** (выполняй в PowerShell на Windows 11):
   ```powershell
   .\.venv\Scripts\ruff.exe check .
   .\.venv\Scripts\ruff.exe format --check .
   .\.venv\Scripts\pyright.exe
   .\.venv\Scripts\pytest.exe
   ```
   При локальных изменениях допускается точечный запуск `pytest` по изменённой области (`.\.venv\Scripts\pytest.exe tests/путь_к_тестам.py`).
