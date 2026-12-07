from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from database import GameRecord


_STATUS_ICONS = {
    "open": "🟢",
    "drawn": "🎲",
    "finished": "🏁",
    "cancelled": "❌",
}


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎁 Создать игру", callback_data="menu:create")],
            [InlineKeyboardButton(text="📋 Мои игры", callback_data="menu:my_games")],
            [InlineKeyboardButton(text="ℹ️ Как играть", callback_data="menu:how_to_play")],
        ]
    )


def back_to_main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Главное меню", callback_data="menu:main")],
        ]
    )


def my_games_keyboard(games: list[GameRecord], user_id: int) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for game in games:
        icon = _STATUS_ICONS.get(game.status, "🎄")
        role_badge = "👑 " if game.creator_id == user_id else ""
        title = game.title if len(game.title) <= 28 else f"{game.title[:27]}…"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{icon} {role_badge}{title}",
                    callback_data=f"game:open:{game.id}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="🎁 Создать новую игру", callback_data="menu:create")])
    rows.append([InlineKeyboardButton(text="🔙 Главное меню", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
