"""Поведенческие тесты для программного хука контроля качества (.agents/hooks/guard_quality.py)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK_PATH = REPO_ROOT / ".agents" / "hooks" / "guard_quality.py"


def _load_guard_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("guard_quality", HOOK_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["guard_quality"] = module
    spec.loader.exec_module(module)
    return module


guard = _load_guard_module()


def test_blocks_empty_test_without_assertions() -> None:
    source = """
from minecraft_bot import __version__

def test_does_nothing():
    value = __version__
    _ = value.strip()
"""
    codes = {v.code for v in guard.analyze_test_source(source)}
    assert "no-assertions" in codes


@pytest.mark.parametrize(
    "assertion_line",
    [
        "assert True",
        "assert not False",
        "assert 1 == 1",
        "assert value == value",
    ],
)
def test_blocks_tautological_assertions(assertion_line: str) -> None:
    source = f"""
from minecraft_bot import __version__

def test_fake():
    value = __version__
    {assertion_line}
"""
    codes = {v.code for v in guard.analyze_test_source(source)}
    assert "tautology-assert" in codes


def test_blocks_swallowed_exceptions() -> None:
    source = """
from minecraft_bot import __version__

def test_ignores_errors():
    try:
        _ = __version__
    except RuntimeError:
        pass
    assert __version__ != ""
"""
    codes = {v.code for v in guard.analyze_test_source(source)}
    assert "swallowed-exception" in codes


def test_blocks_unconditional_skip() -> None:
    source = """
import pytest
from minecraft_bot import __version__

@pytest.mark.skip
def test_disabled():
    assert __version__ != ""

def test_body_skip():
    pytest.skip("temporary")
    assert __version__ != ""
"""
    violations = guard.analyze_test_source(source)
    skip_violations = [v for v in violations if v.code == "unconditional-skip"]
    assert len(skip_violations) == 2


def test_blocks_self_mocking_and_mock_only_module() -> None:
    source = """
from unittest.mock import MagicMock

def test_mock_checks_itself():
    service = MagicMock()
    service.get_players.return_value = 5
    result = service.get_players()
    assert result == 5
"""
    codes = {v.code for v in guard.analyze_test_source(source)}
    assert "self-mocking" in codes
    assert "no-production-import" in codes


def test_blocks_brittle_ui_copy_assertions() -> None:
    source = """
from unittest.mock import AsyncMock
from minecraft_bot import __version__

async def test_handler_ui_copy():
    message = AsyncMock()
    _ = __version__
    await message.answer("Привет! Добро пожаловать в нашего Minecraft бота, выберите команду ниже.")
    message.answer.assert_awaited_once_with(
        "Привет! Добро пожаловать в нашего Minecraft бота, выберите команду ниже."
    )
    assert message.text == "<b>Добро пожаловать</b> на наш сервер!"
"""
    violations = guard.analyze_test_source(source)
    brittle = [v for v in violations if v.code == "brittle-ui-text-assert"]
    assert len(brittle) == 2


def test_allows_real_behavioral_tests() -> None:
    source = """
import pytest
from minecraft_bot import __version__

def test_version_follows_semver_parts():
    parts = __version__.split(".")
    assert len(parts) == 3
    assert all(part.isdigit() for part in parts)

def test_invalid_int_raises_value_error():
    with pytest.raises(ValueError):
        int("not_a_number")
"""
    violations = guard.analyze_test_source(source)
    assert violations == []


def test_blocks_oversized_agents_md() -> None:
    oversized = "# AGENTS\n" + ("правило " * 2500)
    assert len(oversized.encode("utf-8")) > guard.MAX_AGENTS_MD_BYTES
    violations = guard.check_agents_md_size(oversized)
    assert len(violations) == 1
    assert violations[0].code == "agents-md-too-large"


def test_allows_compact_agents_md() -> None:
    compact = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert guard.check_agents_md_size(compact) == []


def test_cli_hook_denies_test_theater_over_stdin_stdout() -> None:
    payload = {
        "cwd": str(REPO_ROOT),
        "toolCall": {
            "id": "toolu_test",
            "name": "write_file",
            "args": {
                "Path": str(REPO_ROOT / "tests" / "test_bad_sample.py"),
                "Content": "def test_empty():\n    assert True\n",
            },
        },
    }
    proc = subprocess.run(
        [sys.executable, "hooks/guard_quality.py"],
        cwd=REPO_ROOT / ".agents",
        input=json.dumps(payload).encode("utf-8"),
        capture_output=True,
        check=True,
        timeout=10,
    )
    output = json.loads(proc.stdout.decode("utf-8"))
    assert output["decision"] == "deny"
    assert "tautology-assert" in output["reason"]
