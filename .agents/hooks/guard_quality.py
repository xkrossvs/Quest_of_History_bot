"""Программный PreToolUse-хук Antigravity для контроля качества.

Блокирует две категории нарушений до записи файла:
1. Разрастание AGENTS.md выше безопасного лимита (16 000 байт при системном капе 24 000 байт).
2. «Театр тестов» в Python-тестах:
   - тесты без реальных проверок (assert / pytest.raises / pytest.warns);
   - тавтологии (assert True, assert x == x, assert 1 == 1);
   - глушение исключений (try ... except: pass);
   - безусловный пропуск тестов (pytest.skip() / @pytest.mark.skip без reason);
   - самозамкнутые моки (тест проверяет собственный мок, а не код проекта);
   - хрупкие проверки точного совпадения длинных строк текста интерфейса.
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAX_AGENTS_MD_BYTES = 16_000
SYSTEM_RULES_HARD_CAP_BYTES = 24_000

_MOCK_CONSTRUCTORS = frozenset({"Mock", "MagicMock", "AsyncMock", "NonCallableMock"})
_PYTEST_BUILTIN_FIXTURES = frozenset(
    {
        "monkeypatch",
        "tmp_path",
        "tmp_path_factory",
        "tmpdir",
        "tmpdir_factory",
        "capsys",
        "capfd",
        "capsysbinary",
        "capfdbinary",
        "caplog",
        "request",
        "mocker",
        "pytestconfig",
        "record_property",
        "recwarn",
        "event_loop",
    }
)
_UI_SEND_METHODS = frozenset(
    {
        "answer",
        "reply",
        "edit_text",
        "edit_caption",
        "send_message",
        "send_photo",
        "send_document",
    }
)
_UI_ATTR_HINTS = frozenset({"text", "caption", "html_text", "md_text"})
_MOCK_ASSERT_PREFIXES = ("assert_called", "assert_awaited", "assert_any_call", "assert_has_calls")
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_HTML_TAG_RE = re.compile(r"</?(?:b|i|u|s|code|pre|strong|em|a|tg-spoiler)\b[^>]*>", re.IGNORECASE)
_STDLIB_AND_TEST_ROOTS = frozenset(sys.stdlib_module_names) | frozenset(
    {"pytest", "unittest", "_pytest", "aiogram", "pydantic", "pydantic_settings"}
)


@dataclass(frozen=True, slots=True)
class Violation:
    """Единичное нарушение, найденное хуком."""

    code: str
    message: str
    line: int | None = None

    def format(self) -> str:
        prefix = f"[{self.code}]"
        if self.line is not None:
            return f"{prefix} (строка {self.line}) {self.message}"
        return f"{prefix} {self.message}"


def is_agents_file(path: Path) -> bool:
    """Проверяет, является ли файл файлом AGENTS.md."""
    return path.name.lower() == "agents.md"


def is_test_python_file(path: Path) -> bool:
    """Определяет Python-файл с автотестами (исключая conftest.py и __init__.py)."""
    if path.suffix.lower() != ".py":
        return False
    name = path.name.lower()
    if name in {"conftest.py", "__init__.py"}:
        return False
    if name.startswith("test_") or name.endswith("_test.py"):
        return True
    parts_lower = [part.lower() for part in path.parts]
    return "tests" in parts_lower


def check_agents_md_size(content: str, max_bytes: int = MAX_AGENTS_MD_BYTES) -> list[Violation]:
    """Проверяет, что AGENTS.md не превышает безопасный лимит размера."""
    byte_size = len(content.encode("utf-8"))
    if byte_size > max_bytes:
        return [
            Violation(
                code="agents-md-too-large",
                message=(
                    f"Размер AGENTS.md ({byte_size} байт) превышает безопасный лимит "
                    f"{max_bytes} байт (системный предел обрезки Antigravity — "
                    f"{SYSTEM_RULES_HARD_CAP_BYTES} байт). Вынесите подробности в "
                    "docs/ или .agents/skills/ и оставьте в AGENTS.md только оглавление."
                ),
            )
        ]
    return []


def _is_brittle_ui_string(value: str) -> bool:
    """Эвристика для длинных многословных UI-строк, эмодзи или HTML-разметки."""
    stripped = value.strip()
    if not stripped:
        return False
    words = stripped.split()
    has_emoji = bool(_EMOJI_RE.search(stripped))
    has_html = bool(_HTML_TAG_RE.search(stripped))
    if has_emoji and len(words) >= 2:
        return True
    if has_html and len(words) >= 2:
        return True
    if "\n" in stripped and len(words) >= 3:
        return True
    return len(words) >= 4 and len(stripped) >= 28


def _expr_looks_like_ui_text(node: ast.AST) -> bool:
    """Проверяет, обращается ли выражение к тексту UI / аргументам ответа бота."""
    if isinstance(node, ast.Attribute) and node.attr in _UI_ATTR_HINTS:
        return True
    if isinstance(node, ast.Subscript):
        text = ast.unparse(node) if hasattr(ast, "unparse") else ""
        lowered = text.lower()
        return any(
            token in lowered
            for token in ("call_args", "messages", ".text", ".caption", "answer", "reply", "edit")
        )
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return node.func.attr in _UI_SEND_METHODS
    return False


def _is_constant_truthy(node: ast.AST) -> bool:
    """Определяет заведомо истинный литерал вроде True, 1, 'ok', not False."""
    if isinstance(node, ast.Constant):
        return bool(node.value)
    if (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.Not)
        and isinstance(node.operand, ast.Constant)
    ):
        return not bool(node.operand.value)
    return False


def _is_identical_comparison(node: ast.Compare) -> bool:
    """Ловит тавтологии вроде `x == x`, `1 == 1`, `a is a`."""
    if len(node.ops) != 1 or len(node.comparators) != 1:
        return False
    op = node.ops[0]
    if not isinstance(op, (ast.Eq, ast.Is, ast.LtE, ast.GtE)):
        return False
    left = node.left
    right = node.comparators[0]
    if isinstance(left, ast.Call) or isinstance(right, ast.Call):
        return False
    return ast.dump(left) == ast.dump(right)


def _get_call_name(call: ast.Call) -> str:
    """Возвращает короткое имя вызываемой функции/метода."""
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return ""


def _get_dotted_name(node: ast.AST) -> str | None:
    """Возвращает имя вида `obj.attr.subattr` для Name/Attribute."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _get_dotted_name(node.value)
        if parent:
            return f"{parent}.{node.attr}"
    return None


def _is_mock_creation(node: ast.AST) -> bool:
    """Определяет вызов конструктора Mock/MagicMock/AsyncMock."""
    if isinstance(node, ast.Call):
        return _get_call_name(node) in _MOCK_CONSTRUCTORS
    return False


def _has_real_verification(func: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Проверяет наличие хотя бы одной реальной проверки в теле теста."""
    for node in ast.walk(func):
        if isinstance(node, ast.Assert):
            return True
        if isinstance(node, ast.Call):
            dotted = _get_dotted_name(node.func) or ""
            short = _get_call_name(node)
            if dotted in {"pytest.raises", "pytest.warns", "pytest.fail"}:
                return True
            if short.startswith(("assert_", "assert", "verify_", "check_")):
                # Исключаем сам вызов assert на пустом моке? Это проверяется отдельно.
                return True
    return False


def _check_tautologies(func: ast.FunctionDef | ast.AsyncFunctionDef) -> list[Violation]:
    violations: list[Violation] = []
    for node in ast.walk(func):
        if not isinstance(node, ast.Assert):
            continue
        test_expr = node.test
        if _is_constant_truthy(test_expr):
            violations.append(
                Violation(
                    code="tautology-assert",
                    line=node.lineno,
                    message=(
                        f"В тесте `{func.name}` найдена пустая проверка-тавтология "
                        "(например `assert True`). Проверяйте реальный результат логики."
                    ),
                )
            )
        elif isinstance(test_expr, ast.Compare) and _is_identical_comparison(test_expr):
            violations.append(
                Violation(
                    code="tautology-assert",
                    line=node.lineno,
                    message=(
                        f"В тесте `{func.name}` сравнивается одно и то же выражение с самим "
                        "собой (`x == x` / `1 == 1`). Такая проверка всегда истинна."
                    ),
                )
            )
    return violations


def _check_swallowed_exceptions(func: ast.FunctionDef | ast.AsyncFunctionDef) -> list[Violation]:
    violations: list[Violation] = []
    for node in ast.walk(func):
        if not isinstance(node, ast.ExceptHandler):
            continue
        meaningful = [
            stmt
            for stmt in node.body
            if not isinstance(stmt, ast.Pass)
            and not (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and (stmt.value.value is Ellipsis or isinstance(stmt.value.value, str))
            )
        ]
        if not meaningful:
            violations.append(
                Violation(
                    code="swallowed-exception",
                    line=node.lineno,
                    message=(
                        f"В тесте `{func.name}` исключение молча проглатывается (`except: pass`). "
                        "Для проверки ожидаемой ошибки используйте `with pytest.raises(...)`."
                    ),
                )
            )
    return violations


def _check_unconditional_skip(func: ast.FunctionDef | ast.AsyncFunctionDef) -> list[Violation]:
    violations: list[Violation] = []
    # Проверка декоратора @pytest.mark.skip без reason
    for dec in func.decorator_list:
        if isinstance(dec, ast.Attribute) and _get_dotted_name(dec) == "pytest.mark.skip":
            violations.append(
                Violation(
                    code="unconditional-skip",
                    line=dec.lineno,
                    message=(
                        f"Тест `{func.name}` помечен `@pytest.mark.skip` без указания причины "
                        "(`reason=...`). Не отключайте тесты молча."
                    ),
                )
            )
        elif isinstance(dec, ast.Call) and _get_dotted_name(dec.func) == "pytest.mark.skip":
            has_reason = any(
                kw.arg == "reason"
                and isinstance(kw.value, ast.Constant)
                and isinstance(kw.value.value, str)
                and kw.value.value.strip()
                for kw in dec.keywords
            ) or (
                bool(dec.args)
                and isinstance(dec.args[0], ast.Constant)
                and isinstance(dec.args[0].value, str)
                and dec.args[0].value.strip()
            )
            if not has_reason:
                violations.append(
                    Violation(
                        code="unconditional-skip",
                        line=dec.lineno,
                        message=(
                            f"Тест `{func.name}` использует `@pytest.mark.skip()` без непустого "
                            "`reason`. Объясните причину или исправьте тест."
                        ),
                    )
                )

    # Прямой безусловный pytest.skip(...) в верхнем теле теста
    for stmt in func.body:
        if (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Call)
            and _get_dotted_name(stmt.value.func) == "pytest.skip"
        ):
            violations.append(
                Violation(
                    code="unconditional-skip",
                    line=stmt.lineno,
                    message=(
                        f"В тесте `{func.name}` найден безусловный `pytest.skip()`. "
                        "Тест должен реально выполняться."
                    ),
                )
            )
    return violations


def _check_self_mocking(func: ast.FunctionDef | ast.AsyncFunctionDef) -> list[Violation]:
    """Ловит ситуацию, когда тест создаёт мок, задаёт ему return_value и тестирует сам этот мок."""
    mock_vars: set[str] = set()
    configured_return_targets: set[str] = set()
    direct_mock_call_results: dict[str, str] = {}  # result_var -> mock_target
    called_mocks_directly: set[str] = set()
    non_mock_calls: set[str] = set()

    for node in ast.walk(func):
        if isinstance(node, ast.Assign):
            if _is_mock_creation(node.value):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        mock_vars.add(target.id)
            # mock.return_value = X или mock.method.return_value = X
            for target in node.targets:
                dotted = _get_dotted_name(target)
                if dotted and dotted.endswith(".return_value"):
                    base = dotted[: -len(".return_value")]
                    root = base.split(".", 1)[0]
                    if root in mock_vars:
                        configured_return_targets.add(base)

    violations: list[Violation] = []

    for node in ast.walk(func):
        # res = mock(...) или res = await mock(...)
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            value = node.value.value if isinstance(node.value, ast.Await) else node.value
            if isinstance(target, ast.Name) and isinstance(value, ast.Call):
                call_target = _get_dotted_name(value.func)
                if (
                    call_target
                    and call_target.split(".", 1)[0] in mock_vars
                    and not call_target.split(".")[-1].startswith("assert")
                ):
                    direct_mock_call_results[target.id] = call_target
                    called_mocks_directly.add(call_target)

        if isinstance(node, ast.Call):
            call_target = _get_dotted_name(node.func)
            if call_target:
                root = call_target.split(".", 1)[0]
                last = call_target.split(".")[-1]
                if root in mock_vars:
                    if not last.startswith("assert"):
                        called_mocks_directly.add(call_target)
                elif last not in _MOCK_CONSTRUCTORS and not last.startswith("assert"):
                    non_mock_calls.add(call_target)

    # 1. Тест напрямую вызвал свой настроенный мок и проверяет его результат / вызов,
    # не вызывая вообще никакого реального кода.
    if called_mocks_directly and not non_mock_calls:
        violations.append(
            Violation(
                code="self-mocking",
                line=func.lineno,
                message=(
                    f"Тест `{func.name}` вызывает и проверяет собственный мок "
                    f"({', '.join(sorted(called_mocks_directly))}) без вызова реального кода "
                    "проекта. Это «театр тестов»."
                ),
            )
        )
        return violations

    # 2. Тест проверяет в assert прямой вызов того же мока, для которого сам задал return_value.
    for node in ast.walk(func):
        if not isinstance(node, ast.Assert):
            continue
        for sub in ast.walk(node.test):
            if isinstance(sub, ast.Call):
                call_target = _get_dotted_name(sub.func)
                if call_target and call_target in configured_return_targets:
                    violations.append(
                        Violation(
                            code="self-mocking",
                            line=node.lineno,
                            message=(
                                f"В тесте `{func.name}` ассерт напрямую проверяет вызов мока "
                                f"`{call_target}`, чей `return_value` задан в этом же тесте."
                            ),
                        )
                    )
                    break
            elif isinstance(sub, ast.Name) and sub.id in direct_mock_call_results:
                mock_target = direct_mock_call_results[sub.id]
                if mock_target in configured_return_targets:
                    violations.append(
                        Violation(
                            code="self-mocking",
                            line=node.lineno,
                            message=(
                                f"В тесте `{func.name}` переменная `{sub.id}` получена прямым "
                                f"вызовом собственного мока `{mock_target}` с захардкоженным "
                                "`return_value`. Тестируйте реальную функцию проекта."
                            ),
                        )
                    )
                    break

    return violations


def _check_brittle_ui_assertions(func: ast.FunctionDef | ast.AsyncFunctionDef) -> list[Violation]:
    """Ловит хрупкие проверки точного совпадения длинных текстов UI."""
    violations: list[Violation] = []

    for node in ast.walk(func):
        # 1. assert message.text == "Привет! Добро пожаловать..."
        if (
            isinstance(node, ast.Assert)
            and isinstance(node.test, ast.Compare)
            and len(node.test.ops) == 1
            and isinstance(node.test.ops[0], ast.Eq)
        ):
            left = node.test.left
            right = node.test.comparators[0]
            str_lit: str | None = None
            other: ast.AST | None = None
            if isinstance(right, ast.Constant) and isinstance(right.value, str):
                str_lit, other = right.value, left
            elif isinstance(left, ast.Constant) and isinstance(left.value, str):
                str_lit, other = left.value, right
            if (
                str_lit is not None
                and other is not None
                and _is_brittle_ui_string(str_lit)
                and _expr_looks_like_ui_text(other)
            ):
                violations.append(
                    Violation(
                        code="brittle-ui-text-assert",
                        line=node.lineno,
                        message=(
                            f"В тесте `{func.name}` найдена хрупкая проверка точного "
                            "совпадения UI-текста через `==`. Такой тест сломается от "
                            "перенесённой буквы или запятой. Проверяйте данные, структуру, "
                            "коды или ключевые значения."
                        ),
                    )
                )

        # 2. message.answer.assert_awaited_once_with("Длинный текст интерфейса...")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            method = node.func.attr
            if method.startswith(_MOCK_ASSERT_PREFIXES):
                receiver = _get_dotted_name(node.func.value) or ""
                receiver_tail = receiver.split(".")[-1]
                if receiver_tail in _UI_SEND_METHODS:
                    all_arg_nodes = list(node.args) + [kw.value for kw in node.keywords]
                    for arg in all_arg_nodes:
                        if (
                            isinstance(arg, ast.Constant)
                            and isinstance(arg.value, str)
                            and _is_brittle_ui_string(arg.value)
                        ):
                            violations.append(
                                Violation(
                                    code="brittle-ui-text-assert",
                                    line=node.lineno,
                                    message=(
                                        f"В тесте `{func.name}` вызов `{receiver}.{method}(...)` "
                                        "жёстко фиксирует длинную строку текста интерфейса. "
                                        "Проверяйте поведение, переданные данные или структуру "
                                        "ответа, а не точное совпадение формулировки."
                                    ),
                                )
                            )
                            break

    return violations


def _module_imports_project_or_custom_code(tree: ast.Module) -> bool:
    """Проверяет, импортирует ли файл хотя бы один проектный/пользовательский модуль."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root not in _STDLIB_AND_TEST_ROOTS:
                    return True
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                return True
            if node.module:
                root = node.module.split(".", 1)[0]
                if root not in _STDLIB_AND_TEST_ROOTS:
                    return True
    # Также допускаем явную динамическую загрузку проектного скрипта через importlib.util
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "spec_from_file_location":
            return True
    return False


def _module_uses_mocks(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _get_call_name(node) in _MOCK_CONSTRUCTORS:
            return True
        if isinstance(node, ast.ImportFrom) and node.module == "unittest.mock":
            return True
    return False


def _collect_test_functions(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    tests: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
            "test_"
        ):
            tests.append(node)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for item in node.body:
                if isinstance(
                    item, (ast.FunctionDef, ast.AsyncFunctionDef)
                ) and item.name.startswith("test_"):
                    tests.append(item)
    return tests


def analyze_test_source(source: str) -> list[Violation]:
    """Анализирует исходный код Python-теста и возвращает список нарушений."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [
            Violation(
                code="syntax-error",
                line=exc.lineno,
                message=f"Синтаксическая ошибка в тестовом файле: {exc.msg}",
            )
        ]

    violations: list[Violation] = []
    test_funcs = _collect_test_functions(tree)

    for func in test_funcs:
        if not _has_real_verification(func):
            violations.append(
                Violation(
                    code="no-assertions",
                    line=func.lineno,
                    message=(
                        f"Тест `{func.name}` не содержит ни одной проверки "
                        "(`assert`, `pytest.raises`, `pytest.warns`)."
                    ),
                )
            )
        violations.extend(_check_tautologies(func))
        violations.extend(_check_swallowed_exceptions(func))
        violations.extend(_check_unconditional_skip(func))
        violations.extend(_check_self_mocking(func))
        violations.extend(_check_brittle_ui_assertions(func))

    # Файл использует моки, но не импортирует код проекта и не использует кастомные фикстуры
    if test_funcs and _module_uses_mocks(tree) and not _module_imports_project_or_custom_code(tree):
        has_custom_fixture = False
        for func in test_funcs:
            param_names = [arg.arg for arg in func.args.args if arg.arg != "self"]
            if any(name not in _PYTEST_BUILTIN_FIXTURES for name in param_names):
                has_custom_fixture = True
                break
        if not has_custom_fixture:
            violations.append(
                Violation(
                    code="no-production-import",
                    line=1,
                    message=(
                        "Тестовый файл использует моки, но не импортирует ни одного модуля "
                        "проекта и не использует проектные фикстуры. Проверяйте реальный код "
                        "приложения, а не изолированные моки."
                    ),
                )
            )

    return violations


def _extract_target_path(tool_name: str, args: dict[str, Any], cwd: str) -> Path | None:
    raw = (
        args.get("Path")
        or args.get("TargetFile")
        or args.get("filePath")
        or args.get("path")
        or args.get("target_file")
    )
    if not isinstance(raw, str) or not raw.strip():
        return None
    p = Path(raw)
    if not p.is_absolute() and cwd:
        p = Path(cwd) / p
    return p


def _simulate_resulting_content(
    tool_name: str, args: dict[str, Any], target_path: Path
) -> str | None:
    """Вычисляет итоговое содержимое файла ДО выполнения write_file / edit_file."""
    existing = ""
    if target_path.exists() and target_path.is_file():
        try:
            existing = target_path.read_text(encoding="utf-8")
        except OSError:
            existing = ""

    if tool_name in {"write_file", "write_to_file"}:
        content = args.get("Content")
        if content is None:
            content = args.get("CodeContent")
        if not isinstance(content, str):
            return None
        if args.get("Append"):
            return existing + content
        return content

    if tool_name == "edit_file":
        result = existing
        edits = args.get("Edits")
        if isinstance(edits, list) and edits:
            for item in edits:
                if not isinstance(item, dict):
                    continue
                target = item.get("Target")
                replacement = item.get("Replacement")
                if isinstance(target, str) and isinstance(replacement, str):
                    result = result.replace(target, replacement)
            return result
        target = args.get("Target")
        replacement = args.get("Replacement")
        if isinstance(target, str) and isinstance(replacement, str):
            return result.replace(target, replacement)
        return None

    if tool_name == "replace_file_content":
        target = args.get("TargetContent")
        replacement = args.get("ReplacementContent")
        if isinstance(target, str) and isinstance(replacement, str):
            return existing.replace(target, replacement)
        return None

    if tool_name == "multi_replace_file_content":
        result = existing
        chunks = args.get("ReplacementChunks")
        if isinstance(chunks, list):
            for chunk in chunks:
                if not isinstance(chunk, dict):
                    continue
                target = chunk.get("TargetContent")
                replacement = chunk.get("ReplacementContent")
                if isinstance(target, str) and isinstance(replacement, str):
                    result = result.replace(target, replacement)
            return result
        return None

    return None


def evaluate_hook_payload(payload: dict[str, Any]) -> dict[str, str]:
    """Обрабатывает входной JSON-пакет PreToolUse и возвращает решение хука."""
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return {"decision": "allow"}

    tool_name = str(tool_call.get("name", ""))
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return {"decision": "allow"}

    cwd = str(payload.get("cwd", os.getcwd()))
    target_path = _extract_target_path(tool_name, args, cwd)
    if target_path is None:
        return {"decision": "allow"}

    resulting_content = _simulate_resulting_content(tool_name, args, target_path)
    if resulting_content is None:
        return {"decision": "allow"}

    violations: list[Violation] = []
    if is_agents_file(target_path):
        violations.extend(check_agents_md_size(resulting_content))
    elif is_test_python_file(target_path):
        violations.extend(analyze_test_source(resulting_content))

    if violations:
        lines = [
            f"Хук качества заблокировал изменение файла `{target_path.name}`:",
            *[f"- {v.format()}" for v in violations],
        ]
        return {"decision": "deny", "reason": "\n".join(lines)}

    return {"decision": "allow"}


def main() -> int:
    raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    if not raw.strip():
        print(json.dumps({"decision": "allow"}))
        return 0
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        print(json.dumps({"decision": "allow"}))
        return 0

    if not isinstance(payload, dict):
        print(json.dumps({"decision": "allow"}))
        return 0

    decision = evaluate_hook_payload(payload)
    # ensure_ascii=True даёт валидный UTF-8 JSON при любой кодовой странице Windows
    print(json.dumps(decision, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
