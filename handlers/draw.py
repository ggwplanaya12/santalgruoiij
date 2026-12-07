from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from database import Database
from handlers.common import build_game_room_view, get_bot_username, parse_callback_ints, safe_edit_text
from keyboards import back_to_game_keyboard, draw_confirm_keyboard
from services import GameService, ReminderScheduler
from utils.dates import format_date_short_ru
from utils.validators import escape_html


router = Router(name="draw")


@router.callback_query(F.data.startswith("game:draw_ask:"))
async def cb_draw_ask(callback: CallbackQuery, db: Database) -> None:
    if callback.from_user is None or callback.data is None:
        await callback.answer()
        return

    parsed = parse_callback_ints(callback.data, 3)
    if not parsed:
        await callback.answer("Некорректные данные.", show_alert=True)
        return
    game_id = parsed[0]

    game = await db.get_game_by_id(game_id)
    if game is None:
        await callback.answer("Игра не найдена.", show_alert=True)
        return
    if game.creator_id != callback.from_user.id:
        await callback.answer("⛔ Только организатор может запустить жеребьёвку.", show_alert=True)
        return
    if game.status != "open":
        await callback.answer("Жеребьёвка уже была проведена или игра закрыта.", show_alert=True)
        return

    participant_count = await db.count_participants(game.id)
    if participant_count < 3:
        await callback.answer(
            f"Недостаточно участников ({participant_count}/3).",
            show_alert=True,
        )
        await safe_edit_text(
            callback,
            f"⚠️ <b>Нельзя запустить жеребьёвку</b>\n\n"
            f"Сейчас в игре подтверждённых участников: <b>{participant_count}</b>.\n"
            f"Для проведения игры нужно минимум <b>3 участника</b>.\n\n"
            f"Пригласите друзей по ссылке или добавьте их вручную 🎄",
            reply_markup=back_to_game_keyboard(game.id),
        )
        return

    pending = await db.get_pending_invitations_for_game(game.id)
    pending_note = ""
    if pending:
        pending_note = (
            f"\n⚠️ <i>Неподтверждённых приглашений: {len(pending)} — "
            f"они не попадут в жеребьёвку и будут отменены.</i>\n"
        )

    text = (
        f"🎁 <b>Готовы начать игру?</b>\n\n"
        f"Количество участников: <b>{participant_count}</b>\n"
        f"Бюджет: <b>{escape_html(game.budget_text)}</b>\n"
        f"Дата вручения: <b>{format_date_short_ru(game.gift_date)}</b>\n"
        f"{pending_note}\n"
        f"После запуска все участники получат личное сообщение со своим получателем, "
        f"а изменять состав участников станет невозможно."
    )
    await safe_edit_text(callback, text, reply_markup=draw_confirm_keyboard(game.id))
    await callback.answer()


@router.callback_query(F.data.startswith("game:draw_yes:"))
async def cb_draw_confirm(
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
    game_id = parsed[0]

    try:
        result = await game_service.run_draw(
            game_id=game_id,
            requester_id=callback.from_user.id,
            bot=bot,
            scheduler=scheduler,
        )
    except PermissionError as exc:
        await callback.answer(f"⛔ {exc}", show_alert=True)
        return
    except ValueError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    summary_lines = [
        "🎄 <b>Жеребьёвка успешно проведена!</b>",
        f"📨 Доставлено сообщений: <b>{result.delivered_count} из {result.total_participants}</b>",
    ]
    if result.failed_deliveries:
        summary_lines.append(
            f"⚠️ Не удалось доставить: <b>{len(result.failed_deliveries)}</b> "
            f"(подробности отправлены вам отдельным сообщением)."
        )

    bot_username = await get_bot_username(bot)
    room_text, room_kb = await build_game_room_view(
        db=db,
        game_service=game_service,
        bot_username=bot_username,
        game=result.game,
        viewer_id=callback.from_user.id,
    )
    await safe_edit_text(
        callback,
        f"{chr(10).join(summary_lines)}\n\n{room_text}",
        reply_markup=room_kb,
    )
    await callback.answer("Жеребьёвка завершена! 🎉")
