from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Config
from database import Database
from handlers.common import WELCOME_TEXT, get_bot_username, safe_edit_text, sync_user
from keyboards import create_game_step_keyboard, game_room_keyboard, main_menu_keyboard
from services import GameService
from utils.dates import format_date_ru, parse_gift_date
from utils.states import CreateGameStates
from utils.validators import escape_html, parse_budget, validate_description, validate_title


router = Router(name="create_game")


@router.callback_query(F.data == "menu:create")
async def cb_start_create_game(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
) -> None:
    await sync_user(db, callback.from_user)
    await state.clear()
    await state.set_state(CreateGameStates.waiting_for_title)

    text = (
        "🎁 <b>Создание игры «Тайный Санта»</b>\n\n"
        "<b>Шаг 1 из 4:</b> Введите название игры\n"
        "<i>Например: «Новый год в офисе» или «Друзья 2026».</i>\n\n"
        "Этот шаг можно пропустить."
    )
    await safe_edit_text(
        callback,
        text,
        reply_markup=create_game_step_keyboard(skip_callback="create:skip_title"),
    )
    await callback.answer()


@router.callback_query(F.data == "create:cancel")
async def cb_cancel_create(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await safe_edit_text(
        callback,
        f"❌ Создание игры отменено.\n\n{WELCOME_TEXT}",
        reply_markup=main_menu_keyboard(),
    )
    await callback.answer("Отменено")


async def _prompt_budget(target: Message | CallbackQuery) -> None:
    text = (
        "💰 <b>Шаг 2 из 4:</b> Укажите бюджет подарка в рублях\n\n"
        "<i>Например: <code>1500</code> или <code>от 500 до 3000</code></i>"
    )
    kb = create_game_step_keyboard()
    if isinstance(target, CallbackQuery):
        await safe_edit_text(target, text, reply_markup=kb)
    else:
        await target.answer(text, reply_markup=kb)


@router.callback_query(CreateGameStates.waiting_for_title, F.data == "create:skip_title")
async def cb_skip_title(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(title="Тайный Санта")
    await state.set_state(CreateGameStates.waiting_for_budget)
    await _prompt_budget(callback)
    await callback.answer()


@router.message(CreateGameStates.waiting_for_title)
async def msg_game_title(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer(
            "Пожалуйста, отправьте название игры текстом или нажмите «⏭ Пропустить».",
            reply_markup=create_game_step_keyboard(skip_callback="create:skip_title"),
        )
        return

    title, err = validate_title(message.text)
    if err or title is None:
        await message.answer(
            f"⚠️ {err}",
            reply_markup=create_game_step_keyboard(skip_callback="create:skip_title"),
        )
        return

    await state.update_data(title=title)
    await state.set_state(CreateGameStates.waiting_for_budget)
    await _prompt_budget(message)


@router.message(CreateGameStates.waiting_for_budget)
async def msg_game_budget(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer(
            "Пожалуйста, введите бюджет текстом (например: <code>1500</code>).",
            reply_markup=create_game_step_keyboard(),
        )
        return

    parsed, err = parse_budget(message.text)
    if err or parsed is None:
        await message.answer(
            f"⚠️ {err}",
            reply_markup=create_game_step_keyboard(),
        )
        return

    await state.update_data(
        budget_text=parsed.display,
        budget_min=parsed.budget_min,
        budget_max=parsed.budget_max,
    )
    await state.set_state(CreateGameStates.waiting_for_date)
    await message.answer(
        "📅 <b>Шаг 3 из 4:</b> Укажите дату вручения подарков\n\n"
        "<i>Например: <code>25 декабря</code>, <code>25.12</code> или <code>25.12.2026</code></i>",
        reply_markup=create_game_step_keyboard(),
    )


@router.message(CreateGameStates.waiting_for_date)
async def msg_game_date(message: Message, state: FSMContext, config: Config) -> None:
    if not message.text:
        await message.answer(
            "Пожалуйста, введите дату вручения текстом (например: <code>25 декабря</code>).",
            reply_markup=create_game_step_keyboard(),
        )
        return

    parsed_date, err = parse_gift_date(message.text, tz=config.timezone)
    if err or parsed_date is None:
        await message.answer(
            f"⚠️ {err}",
            reply_markup=create_game_step_keyboard(),
        )
        return

    await state.update_data(gift_date=parsed_date.isoformat())
    await state.set_state(CreateGameStates.waiting_for_description)
    await message.answer(
        f"✅ Дата вручения: <b>{format_date_ru(parsed_date)}</b>\n\n"
        f"📝 <b>Шаг 4 из 4:</b> Введите дополнительное описание игры "
        f"(место встречи, правила, формат обмена).\n\n"
        f"Этот шаг можно пропустить.",
        reply_markup=create_game_step_keyboard(skip_callback="create:skip_desc"),
    )


async def _finalize_game_creation(
    *,
    target: Message | CallbackQuery,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
    description: str,
) -> None:
    tg_user = target.from_user
    if tg_user is None:
        return

    user_record = await sync_user(db, tg_user)
    data = await state.get_data()
    await state.clear()

    creator_name = user_record.full_name if user_record else (tg_user.full_name or "Организатор")
    game = await db.create_game(
        creator_id=tg_user.id,
        title=data.get("title") or "Тайный Санта",
        budget_text=data["budget_text"],
        budget_min=data["budget_min"],
        budget_max=data["budget_max"],
        gift_date=data["gift_date"],
        description=description,
        creator_display_name=creator_name,
    )

    bot_username = await get_bot_username(bot)
    invite_link = game_service.build_invite_link(bot_username, game.game_code)
    text = game_service.format_created_game_message(game, participant_count=1, invite_link=invite_link)
    kb = game_room_keyboard(game, is_organizer=True)

    if isinstance(target, CallbackQuery):
        await safe_edit_text(target, text, reply_markup=kb)
    else:
        await target.answer(text, reply_markup=kb, disable_web_page_preview=True)


@router.callback_query(CreateGameStates.waiting_for_description, F.data == "create:skip_desc")
async def cb_skip_description(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
) -> None:
    await _finalize_game_creation(
        target=callback,
        state=state,
        db=db,
        game_service=game_service,
        bot=bot,
        description="",
    )
    await callback.answer("Игра создана!")


@router.message(CreateGameStates.waiting_for_description)
async def msg_game_description(
    message: Message,
    state: FSMContext,
    db: Database,
    game_service: GameService,
    bot: Bot,
) -> None:
    if not message.text:
        await message.answer(
            "Пожалуйста, введите описание текстом или нажмите «⏭ Пропустить».",
            reply_markup=create_game_step_keyboard(skip_callback="create:skip_desc"),
        )
        return

    desc, err = validate_description(message.text)
    if err or desc is None:
        await message.answer(
            f"⚠️ {err}",
            reply_markup=create_game_step_keyboard(skip_callback="create:skip_desc"),
        )
        return

    await _finalize_game_creation(
        target=message,
        state=state,
        db=db,
        game_service=game_service,
        bot=bot,
        description=desc,
    )
