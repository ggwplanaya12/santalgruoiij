from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from database import GameRecord, InvitationRecord, ParticipantRecord


def create_game_step_keyboard(*, skip_callback: str | None = None) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if skip_callback:
        rows.append([InlineKeyboardButton(text="⏭ Пропустить", callback_data=skip_callback)])
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="create:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def join_name_keyboard(game_id: int, tg_name: str | None = None) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if tg_name:
        short = tg_name if len(tg_name) <= 24 else f"{tg_name[:23]}…"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"👤 Использовать «{short}»",
                    callback_data=f"join:use_tg_name:{game_id}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="join:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def join_wish_keyboard(game_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⏭ Пропустить", callback_data=f"join:skip_wish:{game_id}")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="join:cancel")],
        ]
    )


def game_room_keyboard(game: GameRecord, *, is_organizer: bool) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if is_organizer:
        if game.status == "open":
            rows.append(
                [InlineKeyboardButton(text="▶️ Начать жеребьёвку", callback_data=f"game:draw_ask:{game.id}")]
            )
            rows.append(
                [InlineKeyboardButton(text="👥 Участники", callback_data=f"game:participants:{game.id}")]
            )
            rows.append(
                [
                    InlineKeyboardButton(
                        text="➕ Добавить участника вручную",
                        callback_data=f"game:manual_add:{game.id}",
                    )
                ]
            )
            rows.append(
                [
                    InlineKeyboardButton(text="⚙️ Настройки игры", callback_data=f"game:settings:{game.id}"),
                    InlineKeyboardButton(text="📝 Моя анкета", callback_data=f"game:my_profile:{game.id}"),
                ]
            )
        elif game.status == "drawn":
            rows.append(
                [InlineKeyboardButton(text="🎁 Мой получатель", callback_data=f"game:my_recipient:{game.id}")]
            )
            rows.append(
                [
                    InlineKeyboardButton(
                        text="📊 Таблица распределения",
                        callback_data=f"game:pairings:{game.id}",
                    )
                ]
            )
            rows.append(
                [InlineKeyboardButton(text="👥 Участники", callback_data=f"game:participants:{game.id}")]
            )
            rows.append(
                [InlineKeyboardButton(text="✅ Завершить игру", callback_data=f"game:finish_ask:{game.id}")]
            )
        elif game.status == "finished":
            rows.append(
                [InlineKeyboardButton(text="🎁 Мой получатель", callback_data=f"game:my_recipient:{game.id}")]
            )
            rows.append(
                [
                    InlineKeyboardButton(
                        text="📊 Таблица распределения",
                        callback_data=f"game:pairings:{game.id}",
                    )
                ]
            )
            rows.append(
                [InlineKeyboardButton(text="👥 Участники", callback_data=f"game:participants:{game.id}")]
            )
    else:
        # Обычный участник
        if game.status == "open":
            rows.append(
                [InlineKeyboardButton(text="📝 Моя анкета и пожелание", callback_data=f"game:my_profile:{game.id}")]
            )
        elif game.status in ("drawn", "finished"):
            rows.append(
                [InlineKeyboardButton(text="🎁 Мой получатель", callback_data=f"game:my_recipient:{game.id}")]
            )

    rows.append([InlineKeyboardButton(text="📋 Мои игры", callback_data="menu:my_games")])
    rows.append([InlineKeyboardButton(text="🔙 Главное меню", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def participants_list_keyboard(
    game: GameRecord,
    participants: list[ParticipantRecord],
    pending_invites: list[InvitationRecord],
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if game.status == "open":
        for p in participants:
            if p.telegram_id == game.creator_id:
                continue
            short_name = p.display_name if len(p.display_name) <= 22 else f"{p.display_name[:21]}…"
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"🗑 Удалить: {short_name}",
                        callback_data=f"game:rm_part_ask:{game.id}:{p.telegram_id}",
                    )
                ]
            )

        for inv in pending_invites:
            label = f"@{inv.target_username}" if inv.target_username else f"ID {inv.target_telegram_id}"
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"❌ Отозвать приглашение ({label})",
                        callback_data=f"game:rm_inv_yes:{game.id}:{inv.id}",
                    )
                ]
            )

        rows.append(
            [
                InlineKeyboardButton(
                    text="➕ Добавить участника вручную",
                    callback_data=f"game:manual_add:{game.id}",
                )
            ]
        )

    rows.append([InlineKeyboardButton(text="🔙 Назад к игре", callback_data=f"game:open:{game.id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def remove_participant_confirm_keyboard(game_id: int, target_tid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🗑 Да, удалить",
                    callback_data=f"game:rm_part_yes:{game_id}:{target_tid}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 Отмена",
                    callback_data=f"game:participants:{game_id}",
                )
            ],
        ]
    )


def manual_add_method_keyboard(game_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="👤 По Telegram username",
                    callback_data=f"game:manual_user:{game_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🆔 По Telegram ID",
                    callback_data=f"game:manual_id:{game_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔙 Назад к игре",
                    callback_data=f"game:open:{game_id}",
                )
            ],
        ]
    )


def settings_keyboard(game: GameRecord) -> InlineKeyboardMarkup:
    reg_button_text = "🔒 Закрыть набор участников" if game.is_registration_open else "🔓 Открыть набор участников"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💰 Изменить бюджет", callback_data=f"game:edit_budget:{game.id}")],
            [InlineKeyboardButton(text="📅 Изменить дату вручения", callback_data=f"game:edit_date:{game.id}")],
            [InlineKeyboardButton(text="✏️ Изменить название", callback_data=f"game:edit_title:{game.id}")],
            [InlineKeyboardButton(text="📝 Изменить описание", callback_data=f"game:edit_desc:{game.id}")],
            [InlineKeyboardButton(text=reg_button_text, callback_data=f"game:toggle_reg:{game.id}")],
            [InlineKeyboardButton(text="🗑 Отменить игру", callback_data=f"game:cancel_ask:{game.id}")],
            [InlineKeyboardButton(text="🔙 Назад к игре", callback_data=f"game:open:{game.id}")],
        ]
    )


def draw_confirm_keyboard(game_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎲 Запустить жеребьёвку", callback_data=f"game:draw_yes:{game_id}")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data=f"game:open:{game_id}")],
        ]
    )


def cancel_game_confirm_keyboard(game_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🗑 Да, отменить игру", callback_data=f"game:cancel_yes:{game_id}")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data=f"game:settings:{game_id}")],
        ]
    )


def finish_game_confirm_keyboard(game_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Да, завершить игру", callback_data=f"game:finish_yes:{game_id}")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data=f"game:open:{game_id}")],
        ]
    )


def profile_keyboard(game_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Изменить имя", callback_data=f"game:edit_my_name:{game_id}")],
            [InlineKeyboardButton(text="🎁 Изменить пожелание", callback_data=f"game:edit_my_wish:{game_id}")],
            [InlineKeyboardButton(text="🔙 Назад к игре", callback_data=f"game:open:{game_id}")],
        ]
    )


def edit_desc_keyboard(game_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🧹 Очистить описание", callback_data=f"game:clear_desc:{game_id}")],
            [InlineKeyboardButton(text="🔙 Отмена", callback_data=f"game:back_fsm:{game_id}")],
        ]
    )


def edit_wish_keyboard(game_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🧹 Очистить пожелание", callback_data=f"game:clear_my_wish:{game_id}")],
            [InlineKeyboardButton(text="🔙 Отмена", callback_data=f"game:back_fsm:{game_id}")],
        ]
    )


def back_to_game_keyboard(game_id: int, *, cancel_fsm: bool = False) -> InlineKeyboardMarkup:
    cb = f"game:back_fsm:{game_id}" if cancel_fsm else f"game:open:{game_id}"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Назад к игре", callback_data=cb)],
        ]
    )


def my_recipient_keyboard(game_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🎄 Открыть игру", callback_data=f"game:open:{game_id}")],
            [InlineKeyboardButton(text="🔙 Главное меню", callback_data="menu:main")],
        ]
    )
