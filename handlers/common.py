from __future__ import annotations

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, User

from database import Database, GameRecord, UserRecord
from keyboards import game_room_keyboard
from services import GameService
from utils.dates import format_date_ru
from utils.validators import escape_html


logger = logging.getLogger(__name__)

WELCOME_TEXT = (
    "🎅 <b>Добро пожаловать в «Тайного Санту»!</b>\n\n"
    "Организуй собственную игру, пригласи друзей и узнай, кому предстоит подарить подарок."
)

HOW_TO_PLAY_TEXT = (
    "ℹ️ <b>Как играть в «Тайного Санту»</b>\n\n"
    "1️⃣ <b>Создай игру</b> — укажи название, бюджет подарка и дату вручения.\n"
    "2️⃣ <b>Пригласи друзей</b> — отправь им уникальную ссылку или добавь вручную по username / Telegram ID.\n"
    "3️⃣ <b>Заполни пожелания</b> — каждый участник указывает имя и пожелание к подарку.\n"
    "4️⃣ <b>Запусти жеребьёвку</b> — когда соберётся минимум 3 участника, организатор запускает распределение.\n"
    "5️⃣ <b>Узнай получателя</b> — бот в личном сообщении пришлёт каждому, кому нужно подарить подарок.\n"
    "6️⃣ <b>Напоминания</b> — бот напомнит за 3 дня и в день вручения подарков 🎄\n\n"
    "🤫 Никто из участников не видит чужих пар — интрига сохраняется до самого праздника!"
)


async def sync_user(db: Database, tg_user: User | None) -> UserRecord | None:
    if tg_user is None:
        return None
    return await db.upsert_user(
        telegram_id=tg_user.id,
        username=tg_user.username,
        first_name=tg_user.first_name or "",
        last_name=tg_user.last_name or "",
        has_started=True,
    )


def parse_callback_ints(data: str, expected_parts: int) -> list[int] | None:
    parts = data.split(":")
    if len(parts) != expected_parts:
        return None
    try:
        return [int(p) for p in parts[2:]]
    except ValueError:
        return None


async def safe_edit_text(
    callback: CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    if callback.message is None:
        return
    try:
        await callback.message.edit_text(
            text=text,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except TelegramBadRequest as exc:
        if "message is not modified" in str(exc).lower():
            return
        await callback.message.answer(
            text=text,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )


async def send_long_text(
    target: Message | CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    *,
    prefer_edit: bool = True,
) -> None:
    """Отправляет текст, разбивая на части при превышении лимита Telegram (4096 символов)."""
    max_len = 3900
    if len(text) <= max_len:
        if isinstance(target, CallbackQuery) and prefer_edit:
            await safe_edit_text(target, text, reply_markup=reply_markup)
        elif isinstance(target, CallbackQuery) and target.message is not None:
            await target.message.answer(text, reply_markup=reply_markup, disable_web_page_preview=True)
        elif isinstance(target, Message):
            await target.answer(text, reply_markup=reply_markup, disable_web_page_preview=True)
        return

    chunks: list[str] = []
    current = ""
    for line in text.split("\n"):
        if len(current) + len(line) + 1 > max_len and current:
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)

    msg = target.message if isinstance(target, CallbackQuery) else target
    if msg is None:
        return

    for idx, chunk in enumerate(chunks):
        kb = reply_markup if idx == len(chunks) - 1 else None
        if idx == 0 and isinstance(target, CallbackQuery) and prefer_edit:
            await safe_edit_text(target, chunk, reply_markup=kb)
        else:
            await msg.answer(chunk, reply_markup=kb, disable_web_page_preview=True)


async def build_game_room_view(
    *,
    db: Database,
    game_service: GameService,
    bot_username: str,
    game: GameRecord,
    viewer_id: int,
) -> tuple[str, InlineKeyboardMarkup]:
    is_organizer = game.creator_id == viewer_id
    participant_count = await db.count_participants(game.id)
    pending_count = (
        len(await db.get_pending_invitations_for_game(game.id))
        if is_organizer and game.status == "open"
        else 0
    )
    own_participant = await db.get_participant(game.id, viewer_id)
    invite_link = (
        game_service.build_invite_link(bot_username, game.game_code)
        if is_organizer and game.status == "open"
        else None
    )

    text = game_service.format_game_room(
        game,
        participant_count=participant_count,
        pending_invites_count=pending_count,
        is_organizer=is_organizer,
        invite_link=invite_link,
        own_participant=own_participant,
    )
    kb = game_room_keyboard(game, is_organizer=is_organizer)
    return text, kb


async def notify_pending_invitations_on_start(
    *,
    message: Message,
    db: Database,
    tg_user: User,
) -> None:
    """Показывает пользователю ожидающие ручные приглашения после нажатия /start."""
    invitations = await db.get_pending_invitations_for_user(tg_user.id, tg_user.username)
    for inv in invitations:
        game = await db.get_game_by_id(inv.game_id)
        if game is None or game.status != "open":
            continue
        if await db.get_participant(game.id, tg_user.id) is not None:
            await db.update_invitation_status(inv.id, "accepted", target_telegram_id=tg_user.id)
            continue

        organizer = await db.get_user_by_id(game.creator_id)
        org_name = organizer.full_name if organizer else "Организатор"

        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="✅ Принять приглашение", callback_data=f"inv:accept:{inv.id}")],
                [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"inv:decline:{inv.id}")],
            ]
        )
        text = (
            f"📨 <b>У тебя есть приглашение в игру «Тайный Санта»!</b>\n\n"
            f"🎄 Игра: <b>{escape_html(game.title)}</b>\n"
            f"👤 Организатор: <b>{escape_html(org_name)}</b>\n"
            f"💰 Бюджет: <b>{escape_html(game.budget_text)}</b>\n"
            f"📅 Дата вручения: <b>{format_date_ru(game.gift_date)}</b>\n\n"
            f"Подтверди участие кнопкой ниже:"
        )
        await message.answer(text, reply_markup=kb)


async def get_bot_username(bot: Bot) -> str:
    me = await bot.get_me()
    return me.username or ""
