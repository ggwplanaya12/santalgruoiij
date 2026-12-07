from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from database import Database
from handlers.common import (
    HOW_TO_PLAY_TEXT,
    WELCOME_TEXT,
    build_game_room_view,
    get_bot_username,
    notify_pending_invitations_on_start,
    safe_edit_text,
    sync_user,
)
from handlers.join_game import start_join_flow
from keyboards import back_to_main_keyboard, main_menu_keyboard, my_games_keyboard
from services import GameService


router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
) -> None:
    await state.clear()
    user = await sync_user(db, message.from_user)

    args = (command.args or "").strip()
    if args.startswith("game_"):
        game_code = args[5:].strip().lower()
        game = await db.get_game_by_code(game_code)
        if game is None:
            await message.answer(
                "❌ Игра по этой ссылке не найдена. Проверьте ссылку у организатора.",
                reply_markup=main_menu_keyboard(),
            )
            return

        if message.from_user is None:
            return

        existing = await db.get_participant(game.id, message.from_user.id)
        if existing is not None:
            bot_username = await get_bot_username(bot)
            text, kb = await build_game_room_view(
                db=db,
                game_service=game_service,
                bot_username=bot_username,
                game=game,
                viewer_id=message.from_user.id,
            )
            await message.answer(
                f"ℹ️ Вы уже участвуете в этой игре!\n\n{text}",
                reply_markup=kb,
                disable_web_page_preview=True,
            )
            return

        await start_join_flow(
            target=message,
            state=state,
            db=db,
            game=game,
            tg_user=message.from_user,
            from_invitation_id=None,
        )
        return

    await message.answer(WELCOME_TEXT, reply_markup=main_menu_keyboard())
    if message.from_user is not None and user is not None:
        await notify_pending_invitations_on_start(message=message, db=db, tg_user=message.from_user)


@router.callback_query(F.data == "menu:main")
async def cb_main_menu(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    await state.clear()
    await sync_user(db, callback.from_user)
    await safe_edit_text(callback, WELCOME_TEXT, reply_markup=main_menu_keyboard())
    await callback.answer()


@router.callback_query(F.data == "menu:how_to_play")
async def cb_how_to_play(callback: CallbackQuery) -> None:
    await safe_edit_text(callback, HOW_TO_PLAY_TEXT, reply_markup=back_to_main_keyboard())
    await callback.answer()


@router.callback_query(F.data == "menu:my_games")
async def cb_my_games(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    await state.clear()
    if callback.from_user is None:
        await callback.answer()
        return

    await sync_user(db, callback.from_user)
    games = await db.get_user_games(callback.from_user.id)

    if not games:
        text = (
            "📋 <b>Мои игры</b>\n\n"
            "У тебя пока нет игр.\n"
            "Создай свою первую игру «Тайный Санта» или перейди по пригласительной ссылке друга! 🎄"
        )
    else:
        text = (
            "📋 <b>Мои игры</b>\n\n"
            "Выбери игру из списка ниже:\n"
            "<i>👑 — ты организатор | 🟢 набор | 🎲 жеребьёвка | 🏁 завершена</i>"
        )

    await safe_edit_text(
        callback,
        text,
        reply_markup=my_games_keyboard(games, callback.from_user.id),
    )
    await callback.answer()
