"""Состояния FSM для режимов администратора."""

from aiogram.fsm.state import State, StatesGroup


class AdminMode(StatesGroup):
    """Состояния работы администратора (режим разработчика / режим игрока)."""

    dev_menu = State()
    player_mode = State()
    adding_word = State()
    confirming_overwrite = State()
    adding_content = State()
