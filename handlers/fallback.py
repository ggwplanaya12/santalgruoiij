from __future__ import annotations

from aiogram import Router
from aiogram.types import CallbackQuery, Message

from handlers.common import WELCOME_TEXT
from keyboards import main_menu_keyboard


router = Router(name="fallback")


@router.callback_query()
async def cb_unhandled(callback: CallbackQuery) -> None:
    await callback.answer("Эта кнопка устарела. Откройте главное меню.", show_alert=False)


@router.message()
async def msg_unhandled(message: Message) -> None:
    await message.answer(
        f"🎅 Используйте кнопки меню ниже для управления играми:\n\n{WELCOME_TEXT}",
        reply_markup=main_menu_keyboard(),
    )
