"""Обработчики команды /start для администраторов и обычных игроков."""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, ReplyKeyboardRemove

from minecraft_bot.bot import texts
from minecraft_bot.bot.filters import IsAdminFilter
from minecraft_bot.bot.keyboards import admin_start_reply_kb

router = Router(name="start")


@router.message(CommandStart(), IsAdminFilter())
async def cmd_start_admin(message: Message, state: FSMContext) -> None:
    """Приветствует администратора и предлагает выбрать режим работы."""
    await state.clear()
    await message.answer(
        texts.ADMIN_START_PROMPT,
        reply_markup=admin_start_reply_kb(),
    )


@router.message(CommandStart())
async def cmd_start_player(message: Message, state: FSMContext) -> None:
    """Приветствует обычного игрока и убирает лишнюю клавиатуру."""
    await state.clear()
    await message.answer(
        texts.PLAYER_WELCOME,
        reply_markup=ReplyKeyboardRemove(),
    )
