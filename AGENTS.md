# Minecraft Telegram Bot — `AGENTS.md`

## О проекте
- **Назначение**: Telegram-бот по Minecraft (детальный функционал будет определён и добавлен поэтапно).
- **Стек**: Python 3.12+, `aiogram 3.x`, `pydantic-settings`.
- **Контроль качества**: `ruff` (линтинг и форматирование), `pyright` (проверка типов), `pytest` + `pytest-asyncio` (тесты).

## Ключевые правила проекта
1. **Опора на Техническую Библию**: перед любым написанием, изменением или ревью кода обязательно учитывай стандарты из [docs/technical-bible.md](docs/technical-bible.md).
2. **Обязательные тесты после значимых правок**: любые значимые изменения (влияющие на логику исполнения кода — хендлеры, сервисы, фильтры, middleware, модели, конфиги, интеграции) должны завершаться прогоном тестов, затрагивающих изменённую область, а также проверками `ruff` и `pyright`. Косметические правки (например, корректировка текста в интерфейсе или документации без изменения логики) прогона тестов не требуют.
3. **Защита от «театра тестов»**: тесты должны проверять реальную логику и граничные случаи (контролируется программным хуком).

## Команды проверок (Windows 11, PowerShell)
```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\pyright.exe
.\.venv\Scripts\pytest.exe
```

## Оглавление документации и кастомизаций
- **Техническая Библия (архитектура, безопасность, стиль, тестирование)**: [docs/technical-bible.md](docs/technical-bible.md)
- **Скилл стандартов разработки бота**: [.agents/skills/telegram-bot-standards/SKILL.md](.agents/skills/telegram-bot-standards/SKILL.md)
- **Программные хуки контроля качества**: [.agents/hooks.json](.agents/hooks.json) → [.agents/hooks/guard_quality.py](.agents/hooks/guard_quality.py)
- **Конфигурация окружения и линтеров**: [pyproject.toml](pyproject.toml)
