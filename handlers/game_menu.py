from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Config
from database import Database, GameRecord
from handlers.common import (
    build_game_room_view,
    get_bot_username,
    parse_callback_ints,
    safe_edit_text,
    send_long_text,
    sync_user,
)
from keyboards import (
    back_to_game_keyboard,
    cancel_game_confirm_keyboard,
    edit_desc_keyboard,
    edit_wish_keyboard,
    finish_game_confirm_keyboard,
    main_menu_keyboard,
    manual_add_method_keyboard,
    my_recipient_keyboard,
    participants_list_keyboard,
    profile_keyboard,
    remove_participant_confirm_keyboard,
    settings_keyboard,
)
from services import GameService, ReminderScheduler
from utils.dates import format_date_ru, parse_gift_date
from utils.states import EditGameStates, ManualInviteStates, ProfileStates
from utils.validators import (
    escape_html,
    parse_budget,
    parse_telegram_id,
    parse_username,
    validate_description,
    validate_name,
    validate_title,
    validate_wishlist,
)


logger = logging.getLogger(__name__)
router = Router(name="game_menu")


async def _require_organizer(
    callback: CallbackQuery,
    db: Database,
    game_id: int,
    *,
    require_open: bool = False,
) -> GameRecord | None:
    if callback.from_user is None:
        await callback.answer()
        return None
    game = await db.get_game_by_id(game_id)
    if game is None:
        await callback.answer("Игра не найдена.", show_alert=True)
        return None
    if game.creator_id != callback.from_user.id:
        await callback.answer("⛔ Доступно только организатору игры.", show_alert=True)
        return None
    if require_open and game.status != "open":
        await callback.answer(
            "Изменения недоступны после запуска жеребьёвки или завершения игры.",
            show_alert=True,
        )
        return None
    return game


async def _show_game_room(
    target: CallbackQuery | Message,
    *,
    db: Database,
    game_service: GameService,
    bot: Bot,
    game: GameRecord,
    viewer_id: int,
    prefix: str = "",
) -> None:
    bot_username = await get_bot_username(bot)
    text, kb = await build_game_room_view(
        db=db,
        game_service=game_service,
        bot_username=bot_username,
        game=game,
        viewer_id=viewer_id,
    )
    full_text = f"{prefix}\n\n{text}" if prefix else text
    if isinstance(target, CallbackQuery):
        await safe_edit_text(target, full_text, reply_markup=kb)
    else:
        await target.answer(full_text, reply_markup=kb, disable_web_page_preview=True)


# ---------- ОТКРЫТИЕ КОМНАТЫ ИГРЫ ----------


@router.callback_query(F.data.startswith("game:open:"))
async def cb_open_game(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return

    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректный идентификатор игры.", show_alert=True)
        return
    game_id = parsed[0]

    await state.clear()
    await sync_user(db, callback.from_user)

    game = await db.get_game_by_id(game_id)
    if game is None:
        await callback.answer("Игра не найдена.", show_alert=True)
        return

    is_member = (
        game.creator_id == callback.from_user.id
        or (await db.get_participant(game.id, callback.from_user.id)) is not None
    )
    if not is_member:
        await callback.answer("⛔ Вы не являетесь участником этой игры.", show_alert=True)
        return

    await _show_game_room(
        callback,
        db=db,
        game_service=game_service,
        bot=bot,
        game=game,
        viewer_id=callback.from_user.id,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:back_fsm:"))
async def cb_back_from_fsm(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    await state.clear()
    if not parsed:
        await callback.answer()
        return
    game = await db.get_game_by_id(parsed[0])
    if game is None:
        await safe_edit_text(callback, "❌ Игра не найдена.", reply_markup=main_menu_keyboard())
        await callback.answer()
        return
    await _show_game_room(
        callback,
        db=db,
        game_service=game_service,
        bot=bot,
        game=game,
        viewer_id=callback.from_user.id,
    )
    await callback.answer("Отменено")


# ---------- СПИСОК УЧАСТНИКОВ И УДАЛЕНИЕ (ОРГАНИЗАТОР) ----------


async def _render_participants_list(
    callback: CallbackQuery,
    db: Database,
    game: GameRecord,
) -> None:
    participants = await db.get_participants(game.id)
    pending_invites = (
        await db.get_pending_invitations_for_game(game.id) if game.status == "open" else []
    )

    lines = [
        f"👥 <b>Участники игры «{escape_html(game.title)}»</b>",
        f"Подтверждённых участников: <b>{len(participants)}</b>",
        "",
    ]

    for idx, p in enumerate(participants, start=1):
        role = " 👑" if p.telegram_id == game.creator_id else ""
        uname = f" (@{escape_html(p.username)})" if p.username else ""
        wish = escape_html(p.wishlist) if p.wishlist else "<i>не указано</i>"
        lines.append(f"{idx}. <b>{escape_html(p.display_name)}</b>{uname}{role}")
        lines.append(f"   Статус: ✅ Участвует")
        lines.append(f"   Пожелание: {wish}")
        lines.append("")

    if pending_invites:
        lines.append(f"⏳ <b>Ожидают подтверждения ({len(pending_invites)}):</b>")
        for inv in pending_invites:
            label = (
                f"@{escape_html(inv.target_username)}"
                if inv.target_username
                else f"ID <code>{inv.target_telegram_id}</code>"
            )
            lines.append(f"• {label} — ⏳ Ожидает подтверждения")
        lines.append("")

    if game.status == "open":
        lines.append("<i>До запуска жеребьёвки можно удалять участников или отзывать приглашения.</i>")
    else:
        lines.append("<i>После запуска жеребьёвки состав участников изменять нельзя.</i>")

    kb = participants_list_keyboard(game, participants, pending_invites)
    await send_long_text(callback, "\n".join(lines), reply_markup=kb)


@router.callback_query(F.data.startswith("game:participants:"))
async def cb_participants(callback: CallbackQuery, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0])
    if game is None:
        return

    await _render_participants_list(callback, db, game)
    await callback.answer()


@router.callback_query(F.data.startswith("game:rm_part_ask:"))
async def cb_remove_participant_ask(callback: CallbackQuery, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 4)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game_id, target_tid = parsed

    game = await _require_organizer(callback, db, game_id, require_open=True)
    if game is None:
        return
    if target_tid == game.creator_id:
        await callback.answer("Организатора нельзя удалить из игры.", show_alert=True)
        return

    participant = await db.get_participant(game_id, target_tid)
    if participant is None:
        await callback.answer("Участник уже удалён.", show_alert=True)
        await _render_participants_list(callback, db, game)
        return

    text = (
        f"🗑 <b>Удалить участника?</b>\n\n"
        f"Вы уверены, что хотите удалить <b>{escape_html(participant.display_name)}</b> "
        f"из игры «{escape_html(game.title)}»?"
    )
    await safe_edit_text(
        callback,
        text,
        reply_markup=remove_participant_confirm_keyboard(game_id, target_tid),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:rm_part_yes:"))
async def cb_remove_participant_confirm(
    callback: CallbackQuery,
    db: Database,
    bot: Bot,
) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 4)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game_id, target_tid = parsed

    game = await _require_organizer(callback, db, game_id, require_open=True)
    if game is None:
        return

    removed = await db.remove_participant(game_id, target_tid)
    if removed:
        await callback.answer("Участник удалён.")
        try:
            await bot.send_message(
                chat_id=target_tid,
                text=f"ℹ️ Организатор удалил вас из списка участников игры «{escape_html(game.title)}».",
            )
        except TelegramAPIError:
            pass
    else:
        await callback.answer("Не удалось удалить участника.", show_alert=True)

    await _render_participants_list(callback, db, game)


@router.callback_query(F.data.startswith("game:rm_inv_yes:"))
async def cb_cancel_pending_invitation(callback: CallbackQuery, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 4)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game_id, inv_id = parsed

    game = await _require_organizer(callback, db, game_id, require_open=True)
    if game is None:
        return

    cancelled = await db.cancel_invitation(inv_id, game_id)
    await callback.answer("Приглашение отозвано." if cancelled else "Приглашение уже неактивно.")
    await _render_participants_list(callback, db, game)


# ---------- РУЧНОЕ ДОБАВЛЕНИЕ УЧАСТНИКА (ОРГАНИЗАТОР) ----------


@router.callback_query(F.data.startswith("game:manual_add:"))
async def cb_manual_add_menu(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    await state.clear()
    text = (
        f"➕ <b>Добавление участника вручную</b>\n\n"
        f"Выберите способ приглашения в игру «{escape_html(game.title)}».\n\n"
        f"<i>Участник получит личное сообщение с запросом подтверждения и будет добавлен "
        f"в игру только после своего согласия.</i>"
    )
    await safe_edit_text(callback, text, reply_markup=manual_add_method_keyboard(game.id))
    await callback.answer()


@router.callback_query(F.data.startswith("game:manual_user:"))
async def cb_manual_add_by_username(
    callback: CallbackQuery, state: FSMContext, db: Database
) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    await state.set_state(ManualInviteStates.waiting_for_username)
    await state.update_data(game_id=game.id)
    await safe_edit_text(
        callback,
        "👤 Введите Telegram <b>username</b> участника:\n\n"
        "<i>Например: <code>@alexey_santa</code> или <code>alexey_santa</code></i>",
        reply_markup=back_to_game_keyboard(game.id, cancel_fsm=True),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:manual_id:"))
async def cb_manual_add_by_id(
    callback: CallbackQuery, state: FSMContext, db: Database
) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    await state.set_state(ManualInviteStates.waiting_for_telegram_id)
    await state.update_data(game_id=game.id)
    await safe_edit_text(
        callback,
        "🆔 Введите числовой <b>Telegram ID</b> участника:\n\n"
        "<i>Например: <code>123456789</code></i>",
        reply_markup=back_to_game_keyboard(game.id, cancel_fsm=True),
    )
    await callback.answer()


@router.message(ManualInviteStates.waiting_for_username)
async def msg_manual_invite_username(
    message: Message,
    state: FSMContext,
    game_service: GameService,
    bot: Bot,
) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    game_id = int(data["game_id"])

    if not message.text:
        await message.answer(
            "Пожалуйста, введите username текстом (например: <code>@alexey</code>).",
            reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True),
        )
        return

    uname, err = parse_username(message.text)
    if err or uname is None:
        await message.answer(
            f"⚠️ {err}",
            reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True),
        )
        return

    await state.clear()
    bot_username = await get_bot_username(bot)
    result = await game_service.invite_participant_manually(
        game_id=game_id,
        organizer_id=message.from_user.id,
        bot=bot,
        bot_username=bot_username,
        username=uname,
    )
    await message.answer(
        result.message,
        reply_markup=manual_add_method_keyboard(game_id),
        disable_web_page_preview=True,
    )


@router.message(ManualInviteStates.waiting_for_telegram_id)
async def msg_manual_invite_id(
    message: Message,
    state: FSMContext,
    game_service: GameService,
    bot: Bot,
) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    game_id = int(data["game_id"])

    if not message.text:
        await message.answer(
            "Пожалуйста, введите числовой Telegram ID текстом.",
            reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True),
        )
        return

    target_id, err = parse_telegram_id(message.text)
    if err or target_id is None:
        await message.answer(
            f"⚠️ {err}",
            reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True),
        )
        return

    await state.clear()
    bot_username = await get_bot_username(bot)
    result = await game_service.invite_participant_manually(
        game_id=game_id,
        organizer_id=message.from_user.id,
        bot=bot,
        bot_username=bot_username,
        telegram_id=target_id,
    )
    await message.answer(
        result.message,
        reply_markup=manual_add_method_keyboard(game_id),
        disable_web_page_preview=True,
    )


# ---------- НАСТРОЙКИ ИГРЫ (ОРГАНИЗАТОР, ДО ЖЕРЕБЬЁВКИ) ----------


def _format_settings_text(game: GameRecord) -> str:
    reg_state = "🟢 Открыт" if game.is_registration_open else "🔒 Закрыт"
    desc = escape_html(game.description) if game.description else "<i>не указано</i>"
    return (
        f"⚙️ <b>Настройки игры «{escape_html(game.title)}»</b>\n\n"
        f"💰 Бюджет: <b>{escape_html(game.budget_text)}</b>\n"
        f"📅 Дата вручения: <b>{format_date_ru(game.gift_date)}</b>\n"
        f"📝 Описание: {desc}\n"
        f"🚪 Набор участников: {reg_state}\n\n"
        f"Выберите параметр для изменения:"
    )


@router.callback_query(F.data.startswith("game:settings:"))
async def cb_settings(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    await state.clear()
    await safe_edit_text(
        callback,
        _format_settings_text(game),
        reply_markup=settings_keyboard(game),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:toggle_reg:"))
async def cb_toggle_registration(callback: CallbackQuery, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    new_open = not game.is_registration_open
    await db.set_game_registration_open(game.id, new_open)
    updated = await db.get_game_by_id(game.id)
    assert updated is not None

    await safe_edit_text(
        callback,
        _format_settings_text(updated),
        reply_markup=settings_keyboard(updated),
    )
    await callback.answer("Набор открыт" if new_open else "Набор закрыт")


@router.callback_query(F.data.startswith("game:edit_budget:"))
async def cb_edit_budget(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    await state.set_state(EditGameStates.waiting_for_budget)
    await state.update_data(game_id=game.id)
    await safe_edit_text(
        callback,
        f"💰 Текущий бюджет: <b>{escape_html(game.budget_text)}</b>\n\n"
        f"Введите новый бюджет в рублях (например: <code>2000</code> или <code>от 500 до 3000</code>):",
        reply_markup=back_to_game_keyboard(game.id, cancel_fsm=True),
    )
    await callback.answer()


@router.message(EditGameStates.waiting_for_budget)
async def msg_edit_budget(
    message: Message, state: FSMContext, db: Database
) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    game_id = int(data["game_id"])

    if not message.text:
        await message.answer(
            "Введите новый бюджет текстом.",
            reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True),
        )
        return

    parsed, err = parse_budget(message.text)
    if err or parsed is None:
        await message.answer(f"⚠️ {err}", reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True))
        return

    game = await db.get_game_by_id(game_id)
    if game is None or game.creator_id != message.from_user.id or game.status != "open":
        await state.clear()
        await message.answer("❌ Не удалось изменить бюджет: игра недоступна для редактирования.")
        return

    await db.update_game_budget(game_id, parsed.display, parsed.budget_min, parsed.budget_max)
    await state.clear()
    updated = await db.get_game_by_id(game_id)
    assert updated is not None
    await message.answer(
        f"✅ Бюджет обновлён: <b>{escape_html(updated.budget_text)}</b>\n\n{_format_settings_text(updated)}",
        reply_markup=settings_keyboard(updated),
    )


@router.callback_query(F.data.startswith("game:edit_date:"))
async def cb_edit_date(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    await state.set_state(EditGameStates.waiting_for_date)
    await state.update_data(game_id=game.id)
    await safe_edit_text(
        callback,
        f"📅 Текущая дата вручения: <b>{format_date_ru(game.gift_date)}</b>\n\n"
        f"Введите новую дату (например: <code>25 декабря</code> или <code>25.12.2026</code>):",
        reply_markup=back_to_game_keyboard(game.id, cancel_fsm=True),
    )
    await callback.answer()


@router.message(EditGameStates.waiting_for_date)
async def msg_edit_date(
    message: Message, state: FSMContext, db: Database, config: Config
) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    game_id = int(data["game_id"])

    if not message.text:
        await message.answer(
            "Введите новую дату текстом.",
            reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True),
        )
        return

    parsed_date, err = parse_gift_date(message.text, tz=config.timezone)
    if err or parsed_date is None:
        await message.answer(f"⚠️ {err}", reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True))
        return

    game = await db.get_game_by_id(game_id)
    if game is None or game.creator_id != message.from_user.id or game.status != "open":
        await state.clear()
        await message.answer("❌ Не удалось изменить дату: игра недоступна для редактирования.")
        return

    await db.update_game_date(game_id, parsed_date.isoformat())
    await state.clear()
    updated = await db.get_game_by_id(game_id)
    assert updated is not None
    await message.answer(
        f"✅ Дата вручения обновлена: <b>{format_date_ru(updated.gift_date)}</b>\n\n"
        f"{_format_settings_text(updated)}",
        reply_markup=settings_keyboard(updated),
    )


@router.callback_query(F.data.startswith("game:edit_title:"))
async def cb_edit_title(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    await state.set_state(EditGameStates.waiting_for_title)
    await state.update_data(game_id=game.id)
    await safe_edit_text(
        callback,
        f"✏️ Текущее название: <b>{escape_html(game.title)}</b>\n\nВведите новое название игры:",
        reply_markup=back_to_game_keyboard(game.id, cancel_fsm=True),
    )
    await callback.answer()


@router.message(EditGameStates.waiting_for_title)
async def msg_edit_title(message: Message, state: FSMContext, db: Database) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    game_id = int(data["game_id"])

    if not message.text:
        await message.answer(
            "Введите название текстом.",
            reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True),
        )
        return

    title, err = validate_title(message.text)
    if err or title is None:
        await message.answer(f"⚠️ {err}", reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True))
        return

    game = await db.get_game_by_id(game_id)
    if game is None or game.creator_id != message.from_user.id or game.status != "open":
        await state.clear()
        await message.answer("❌ Игра недоступна для редактирования.")
        return

    await db.update_game_title(game_id, title)
    await state.clear()
    updated = await db.get_game_by_id(game_id)
    assert updated is not None
    await message.answer(
        f"✅ Название обновлено!\n\n{_format_settings_text(updated)}",
        reply_markup=settings_keyboard(updated),
    )


@router.callback_query(F.data.startswith("game:edit_desc:"))
async def cb_edit_desc(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    await state.set_state(EditGameStates.waiting_for_description)
    await state.update_data(game_id=game.id)
    await safe_edit_text(
        callback,
        "📝 Введите новое описание игры или нажмите «🧹 Очистить описание»:",
        reply_markup=edit_desc_keyboard(game.id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:clear_desc:"))
async def cb_clear_desc(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    await db.update_game_description(game.id, "")
    await state.clear()
    updated = await db.get_game_by_id(game.id)
    assert updated is not None
    await safe_edit_text(
        callback,
        f"✅ Описание очищено.\n\n{_format_settings_text(updated)}",
        reply_markup=settings_keyboard(updated),
    )
    await callback.answer("Описание очищено")


@router.message(EditGameStates.waiting_for_description)
async def msg_edit_desc(message: Message, state: FSMContext, db: Database) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    game_id = int(data["game_id"])

    if not message.text:
        await message.answer("Введите описание текстом.", reply_markup=edit_desc_keyboard(game_id))
        return

    desc, err = validate_description(message.text)
    if err or desc is None:
        await message.answer(f"⚠️ {err}", reply_markup=edit_desc_keyboard(game_id))
        return

    game = await db.get_game_by_id(game_id)
    if game is None or game.creator_id != message.from_user.id or game.status != "open":
        await state.clear()
        await message.answer("❌ Игра недоступна для редактирования.")
        return

    await db.update_game_description(game_id, desc)
    await state.clear()
    updated = await db.get_game_by_id(game_id)
    assert updated is not None
    await message.answer(
        f"✅ Описание обновлено!\n\n{_format_settings_text(updated)}",
        reply_markup=settings_keyboard(updated),
    )


# ---------- ОТМЕНА И ЗАВЕРШЕНИЕ ИГРЫ (ОРГАНИЗАТОР) ----------


@router.callback_query(F.data.startswith("game:cancel_ask:"))
async def cb_cancel_game_ask(callback: CallbackQuery, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    await safe_edit_text(
        callback,
        f"🗑 <b>Отменить игру «{escape_html(game.title)}»?</b>\n\n"
        f"Все участники получат уведомление об отмене. Это действие необратимо.",
        reply_markup=cancel_game_confirm_keyboard(game.id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:cancel_yes:"))
async def cb_cancel_game_confirm(
    callback: CallbackQuery,
    db: Database,
    game_service: GameService,
    bot: Bot,
) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0], require_open=True)
    if game is None:
        return

    participants = await db.get_participants(game.id)
    ok = await db.cancel_game(game.id)
    if not ok:
        await callback.answer("Не удалось отменить игру.", show_alert=True)
        return

    await game_service.notify_game_cancelled(bot, game, participants)
    await safe_edit_text(
        callback,
        f"❌ Игра <b>«{escape_html(game.title)}»</b> отменена.",
        reply_markup=main_menu_keyboard(),
    )
    await callback.answer("Игра отменена")


@router.callback_query(F.data.startswith("game:finish_ask:"))
async def cb_finish_game_ask(callback: CallbackQuery, db: Database) -> None:
    if callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0])
    if game is None:
        return
    if game.status != "drawn":
        await callback.answer("Завершить можно только игру после жеребьёвки.", show_alert=True)
        return

    await safe_edit_text(
        callback,
        f"🏁 <b>Завершить игру «{escape_html(game.title)}»?</b>\n\n"
        f"Напоминания будут отключены, а игра перейдёт в архив. "
        f"Участники всё равно смогут посмотреть своего получателя.",
        reply_markup=finish_game_confirm_keyboard(game.id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:finish_yes:"))
async def cb_finish_game_confirm(
    callback: CallbackQuery,
    db: Database,
    game_service: GameService,
    scheduler: ReminderScheduler,
    bot: Bot,
) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game = await _require_organizer(callback, db, parsed[0])
    if game is None:
        return
    if game.status != "drawn":
        await callback.answer("Игра уже завершена или жеребьёвка не проведена.", show_alert=True)
        return

    ok = await db.finish_game(game.id)
    if ok:
        scheduler.cancel_game_reminders(game.id)
    updated = await db.get_game_by_id(game.id)
    assert updated is not None

    await _show_game_room(
        callback,
        db=db,
        game_service=game_service,
        bot=bot,
        game=updated,
        viewer_id=callback.from_user.id,
        prefix="🏁 <b>Игра завершена! Спасибо за праздник! 🎄</b>",
    )
    await callback.answer("Игра завершена")


# ---------- ПРОСМОТР ПОЛУЧАТЕЛЯ И ТАБЛИЦЫ РАСПРЕДЕЛЕНИЯ ----------


@router.callback_query(F.data.startswith("game:my_recipient:"))
async def cb_my_recipient(
    callback: CallbackQuery,
    game_service: GameService,
) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game_id = parsed[0]

    try:
        game, assignment = await game_service.get_recipient_for_user(game_id, callback.from_user.id)
    except (ValueError, PermissionError) as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    text = game_service.format_my_recipient(game, assignment)
    await safe_edit_text(callback, text, reply_markup=my_recipient_keyboard(game.id))
    await callback.answer()


@router.callback_query(F.data.startswith("game:pairings:"))
async def cb_organizer_pairings(
    callback: CallbackQuery,
    game_service: GameService,
) -> None:
    """Строго только для организатора игры."""
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game_id = parsed[0]

    try:
        text = await game_service.get_organizer_pairings_text(game_id, callback.from_user.id)
    except PermissionError as exc:
        await callback.answer(f"⛔ {exc}", show_alert=True)
        return
    except ValueError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    await send_long_text(callback, text, reply_markup=back_to_game_keyboard(game_id))
    await callback.answer()


# ---------- РЕДАКТИРОВАНИЕ СОБСТВЕННОЙ АНКЕТЫ (УЧАСТНИК, ДО ЖЕРЕБЬЁВКИ) ----------


@router.callback_query(F.data.startswith("game:my_profile:"))
async def cb_my_profile(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game_id = parsed[0]

    await state.clear()
    game = await db.get_game_by_id(game_id)
    if game is None or game.status != "open":
        await callback.answer("Анкету можно менять только до запуска жеребьёвки.", show_alert=True)
        return

    participant = await db.get_participant(game_id, callback.from_user.id)
    if participant is None:
        await callback.answer("Вы не участвуете в этой игре.", show_alert=True)
        return

    wish = escape_html(participant.wishlist) if participant.wishlist else "<i>не указано</i>"
    text = (
        f"📝 <b>Твоя анкета в игре «{escape_html(game.title)}»</b>\n\n"
        f"👤 Имя: <b>{escape_html(participant.display_name)}</b>\n"
        f"🎁 Пожелание: {wish}\n\n"
        f"<i>До запуска жеребьёвки ты можешь изменить имя или пожелание к подарку.</i>"
    )
    await safe_edit_text(callback, text, reply_markup=profile_keyboard(game_id))
    await callback.answer()


@router.callback_query(F.data.startswith("game:edit_my_name:"))
async def cb_edit_my_name(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game_id = parsed[0]

    game = await db.get_game_by_id(game_id)
    if game is None or game.status != "open":
        await callback.answer("Редактирование доступно только до жеребьёвки.", show_alert=True)
        return
    if await db.get_participant(game_id, callback.from_user.id) is None:
        await callback.answer("Вы не участвуете в этой игре.", show_alert=True)
        return

    await state.set_state(ProfileStates.waiting_for_name)
    await state.update_data(game_id=game_id)
    await safe_edit_text(
        callback,
        "✏️ Введите ваше новое имя или псевдоним для этой игры:",
        reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True),
    )
    await callback.answer()


@router.message(ProfileStates.waiting_for_name)
async def msg_edit_my_name(
    message: Message,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    game_id = int(data["game_id"])

    if not message.text:
        await message.answer(
            "Введите имя текстом.", reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True)
        )
        return

    valid_name, err = validate_name(message.text)
    if err or valid_name is None:
        await message.answer(f"⚠️ {err}", reply_markup=back_to_game_keyboard(game_id, cancel_fsm=True))
        return

    ok = await db.update_participant_profile(game_id, message.from_user.id, display_name=valid_name)
    await state.clear()
    game = await db.get_game_by_id(game_id)
    if not ok or game is None:
        await message.answer("❌ Не удалось обновить имя: возможно, жеребьёвка уже началась.")
        return

    await _show_game_room(
        message,
        db=db,
        game_service=game_service,
        bot=bot,
        game=game,
        viewer_id=message.from_user.id,
        prefix=f"✅ Имя обновлено: <b>{escape_html(valid_name)}</b>",
    )


@router.callback_query(F.data.startswith("game:edit_my_wish:"))
async def cb_edit_my_wish(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game_id = parsed[0]

    game = await db.get_game_by_id(game_id)
    if game is None or game.status != "open":
        await callback.answer("Редактирование доступно только до жеребьёвки.", show_alert=True)
        return
    if await db.get_participant(game_id, callback.from_user.id) is None:
        await callback.answer("Вы не участвуете в этой игре.", show_alert=True)
        return

    await state.set_state(ProfileStates.waiting_for_wishlist)
    await state.update_data(game_id=game_id)
    await safe_edit_text(
        callback,
        "🎁 Напишите новое пожелание к подарку или нажмите «🧹 Очистить пожелание»:",
        reply_markup=edit_wish_keyboard(game_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("game:clear_my_wish:"))
async def cb_clear_my_wish(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return
    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game_id = parsed[0]

    await state.clear()
    ok = await db.update_participant_profile(game_id, callback.from_user.id, wishlist="")
    game = await db.get_game_by_id(game_id)
    if not ok or game is None:
        await callback.answer("Не удалось очистить пожелание.", show_alert=True)
        return

    await _show_game_room(
        callback,
        db=db,
        game_service=game_service,
        bot=bot,
        game=game,
        viewer_id=callback.from_user.id,
        prefix="✅ Пожелание очищено.",
    )
    await callback.answer("Пожелание очищено")


@router.message(ProfileStates.waiting_for_wishlist)
async def msg_edit_my_wish(
    message: Message,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    game_id = int(data["game_id"])

    if not message.text:
        await message.answer("Введите пожелание текстом.", reply_markup=edit_wish_keyboard(game_id))
        return

    wish, err = validate_wishlist(message.text)
    if err or wish is None:
        await message.answer(f"⚠️ {err}", reply_markup=edit_wish_keyboard(game_id))
        return

    ok = await db.update_participant_profile(game_id, message.from_user.id, wishlist=wish)
    await state.clear()
    game = await db.get_game_by_id(game_id)
    if not ok or game is None:
        await message.answer("❌ Не удалось обновить пожелание: возможно, жеребьёвка уже началась.")
        return

    await _show_game_room(
        message,
        db=db,
        game_service=game_service,
        bot=bot,
        game=game,
        viewer_id=message.from_user.id,
        prefix="✅ Пожелание обновлено!",
    )
