from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, User

from database import Database, GameRecord
from handlers.common import WELCOME_TEXT, parse_callback_ints, safe_edit_text, sync_user
from keyboards import join_name_keyboard, join_wish_keyboard, main_menu_keyboard
from services import GameService
from utils.dates import format_date_ru
from utils.states import JoinGameStates
from utils.validators import escape_html, validate_name, validate_wishlist


logger = logging.getLogger(__name__)
router = Router(name="join_game")


async def start_join_flow(
    *,
    target: Message | CallbackQuery,
    state: FSMContext,
    db: Database,
    game: GameRecord,
    tg_user: User,
    from_invitation_id: int | None = None,
) -> None:
    """Проверяет возможность входа в игру и запускает 2-шаговую регистрацию участника."""
    async def _reply(text: str, kb: InlineKeyboardMarkup | None = None) -> None:
        if isinstance(target, CallbackQuery):
            await safe_edit_text(target, text, reply_markup=kb)
        else:
            await target.answer(text, reply_markup=kb)

    if game.status == "drawn":
        await _reply(
            "❄️ К сожалению, жеребьёвка в этой игре уже проведена — новые участники не принимаются.",
            main_menu_keyboard(),
        )
        return
    if game.status == "finished":
        await _reply("🏁 Эта игра уже завершена.", main_menu_keyboard())
        return
    if game.status == "cancelled":
        await _reply("❌ Эта игра была отменена организатором.", main_menu_keyboard())
        return

    if not game.is_registration_open and from_invitation_id is None:
        # Проверяем, нет ли персонального приглашения
        has_inv = await db.has_pending_invitation(
            game.id, target_telegram_id=tg_user.id, target_username=tg_user.username
        )
        if not has_inv:
            await _reply(
                "🔒 Организатор закрыл набор новых участников в эту игру.",
                main_menu_keyboard(),
            )
            return

    if await db.get_participant(game.id, tg_user.id) is not None:
        await _reply(
            "ℹ️ Вы уже участвуете в этой игре!",
            InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="🎄 Открыть игру", callback_data=f"game:open:{game.id}")],
                    [InlineKeyboardButton(text="🔙 Главное меню", callback_data="menu:main")],
                ]
            ),
        )
        return

    tg_name = " ".join(p for p in (tg_user.first_name, tg_user.last_name) if p).strip() or None
    await state.clear()
    await state.set_state(JoinGameStates.waiting_for_name)
    await state.update_data(game_id=game.id, invitation_id=from_invitation_id)

    info_lines = [
        f"🎄 <b>Присоединение к игре «{escape_html(game.title)}»</b>",
        "",
        f"💰 Бюджет: <b>{escape_html(game.budget_text)}</b>",
        f"📅 Дата вручения: <b>{format_date_ru(game.gift_date)}</b>",
    ]
    if game.description:
        info_lines.append(f"📝 Описание: {escape_html(game.description)}")
    info_lines.extend(
        [
            "",
            "<b>Шаг 1 из 2:</b> Введите ваше имя или псевдоним, под которым вас увидят в игре:",
        ]
    )

    await _reply("\n".join(info_lines), join_name_keyboard(game.id, tg_name=tg_name))


@router.callback_query(F.data.startswith("inv:accept:"))
async def cb_accept_invitation(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return

    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    inv_id = parsed[0]

    await sync_user(db, callback.from_user)
    inv = await db.get_invitation_by_id(inv_id)
    if inv is None or inv.status != "pending":
        await callback.answer("Приглашение уже недействительно.", show_alert=True)
        await safe_edit_text(
            callback,
            "ℹ️ Это приглашение больше не активно.",
            reply_markup=main_menu_keyboard(),
        )
        return

    # Проверяем, что приглашение действительно предназначено этому пользователю
    norm_uname = (callback.from_user.username or "").lower()
    matches_id = inv.target_telegram_id == callback.from_user.id
    matches_uname = bool(inv.target_username and norm_uname and inv.target_username == norm_uname)
    if not (matches_id or matches_uname):
        await callback.answer("⛔ Это приглашение предназначено другому пользователю.", show_alert=True)
        return

    game = await db.get_game_by_id(inv.game_id)
    if game is None:
        await callback.answer("Игра не найдена.", show_alert=True)
        return

    await start_join_flow(
        target=callback,
        state=state,
        db=db,
        game=game,
        tg_user=callback.from_user,
        from_invitation_id=inv.id,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("inv:decline:"))
async def cb_decline_invitation(
    callback: CallbackQuery,
    db: Database,
    bot: Bot,
) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return

    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    inv_id = parsed[0]

    user_record = await sync_user(db, callback.from_user)
    inv = await db.get_invitation_by_id(inv_id)
    if inv is None or inv.status != "pending":
        await callback.answer("Приглашение уже обработано.", show_alert=True)
        return

    norm_uname = (callback.from_user.username or "").lower()
    matches_id = inv.target_telegram_id == callback.from_user.id
    matches_uname = bool(inv.target_username and norm_uname and inv.target_username == norm_uname)
    if not (matches_id or matches_uname):
        await callback.answer("⛔ Это приглашение предназначено другому пользователю.", show_alert=True)
        return

    await db.update_invitation_status(inv.id, "declined", target_telegram_id=callback.from_user.id)
    game = await db.get_game_by_id(inv.game_id)

    await safe_edit_text(
        callback,
        "❌ Вы отклонили приглашение в игру.",
        reply_markup=main_menu_keyboard(),
    )
    await callback.answer("Приглашение отклонено")

    if game is not None:
        who = user_record.full_name if user_record else str(callback.from_user.id)
        try:
            await bot.send_message(
                chat_id=game.creator_id,
                text=(
                    f"ℹ️ Пользователь <b>{escape_html(who)}</b> отклонил приглашение "
                    f"в игру «{escape_html(game.title)}»."
                ),
            )
        except TelegramAPIError as exc:
            logger.warning("Не удалось уведомить организатора об отказе: %s", exc)


@router.callback_query(F.data == "join:cancel")
async def cb_cancel_join(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await safe_edit_text(
        callback,
        f"❌ Регистрация отменена.\n\n{WELCOME_TEXT}",
        reply_markup=main_menu_keyboard(),
    )
    await callback.answer("Отменено")


async def _prompt_wishlist(target: Message | CallbackQuery, game_id: int, display_name: str) -> None:
    text = (
        f"✅ Имя: <b>{escape_html(display_name)}</b>\n\n"
        f"<b>Шаг 2 из 2:</b> Напишите ваше пожелание к подарку "
        f"(что любите, чему будете рады или что точно не дарить).\n\n"
        f"<i>Пример: «Не дарить косметику, люблю компьютерные аксессуары».</i>\n\n"
        f"Этот шаг можно пропустить."
    )
    kb = join_wish_keyboard(game_id)
    if isinstance(target, CallbackQuery):
        await safe_edit_text(target, text, reply_markup=kb)
    else:
        await target.answer(text, reply_markup=kb)


@router.callback_query(JoinGameStates.waiting_for_name, F.data.startswith("join:use_tg_name:"))
async def cb_use_tg_name(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user is None:
        await callback.answer()
        return

    tg_name = " ".join(
        p for p in (callback.from_user.first_name, callback.from_user.last_name) if p
    ).strip()
    valid_name, err = validate_name(tg_name)
    if err or valid_name is None:
        await callback.answer("Имя из профиля не подходит, введите имя вручную.", show_alert=True)
        return

    data = await state.get_data()
    game_id = int(data["game_id"])
    await state.update_data(display_name=valid_name)
    await state.set_state(JoinGameStates.waiting_for_wishlist)
    await _prompt_wishlist(callback, game_id, valid_name)
    await callback.answer()


@router.message(JoinGameStates.waiting_for_name)
async def msg_join_name(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    game_id = int(data["game_id"])
    tg_name = None
    if message.from_user:
        tg_name = " ".join(
            p for p in (message.from_user.first_name, message.from_user.last_name) if p
        ).strip() or None

    if not message.text:
        await message.answer(
            "Пожалуйста, введите ваше имя текстом.",
            reply_markup=join_name_keyboard(game_id, tg_name=tg_name),
        )
        return

    valid_name, err = validate_name(message.text)
    if err or valid_name is None:
        await message.answer(
            f"⚠️ {err}",
            reply_markup=join_name_keyboard(game_id, tg_name=tg_name),
        )
        return

    await state.update_data(display_name=valid_name)
    await state.set_state(JoinGameStates.waiting_for_wishlist)
    await _prompt_wishlist(message, game_id, valid_name)


async def _complete_join(
    *,
    target: Message | CallbackQuery,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
    wishlist: str,
) -> None:
    tg_user = target.from_user
    if tg_user is None:
        return

    await sync_user(db, tg_user)
    data = await state.get_data()
    await state.clear()

    game_id = int(data["game_id"])
    display_name = str(data["display_name"])

    async def _reply(text: str, kb: InlineKeyboardMarkup) -> None:
        if isinstance(target, CallbackQuery):
            await safe_edit_text(target, text, reply_markup=kb)
        else:
            await target.answer(text, reply_markup=kb)

    try:
        participant = await db.add_participant(
            game_id=game_id,
            telegram_id=tg_user.id,
            display_name=display_name,
            wishlist=wishlist,
            username=tg_user.username,
        )
    except ValueError as exc:
        await _reply(f"⚠️ {escape_html(str(exc))}", main_menu_keyboard())
        return

    game = await db.get_game_by_id(game_id)
    total_count = await db.count_participants(game_id)

    confirm_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎄 Открыть игру", callback_data=f"game:open:{game_id}")],
            [InlineKeyboardButton(text="🔙 Главное меню", callback_data="menu:main")],
        ]
    )
    confirm_text = (
        "🎅 <b>Ты успешно присоединился к игре!</b>\n\n"
        "Организатор увидит тебя в списке участников.\n"
        "Как только начнётся жеребьёвка, бот пришлёт тебе имя твоего получателя в личные сообщения! 🎄"
    )
    await _reply(confirm_text, confirm_kb)

    if game is not None:
        await game_service.notify_organizer_joined(bot, game, participant, total_count)


@router.callback_query(JoinGameStates.waiting_for_wishlist, F.data.startswith("join:skip_wish:"))
async def cb_skip_wishlist(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
) -> None:
    await _complete_join(
        target=callback,
        state=state,
        db=db,
        game_service=game_service,
        bot=bot,
        wishlist="",
    )
    await callback.answer("Вы в игре!")


@router.message(JoinGameStates.waiting_for_wishlist)
async def msg_join_wishlist(
    message: Message,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
) -> None:
    data = await state.get_data()
    game_id = int(data["game_id"])

    if not message.text:
        await message.answer(
            "Пожалуйста, напишите пожелание текстом или нажмите «⏭ Пропустить».",
            reply_markup=join_wish_keyboard(game_id),
        )
        return

    wish, err = validate_wishlist(message.text)
    if err or wish is None:
        await message.answer(f"⚠️ {err}", reply_markup=join_wish_keyboard(game_id))
        return

    await _complete_join(
        target=message,
        state=state,
        db=db,
        game_service=game_service,
        bot=bot,
        wishlist=wish,
    )
