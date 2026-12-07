from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from database import AssignmentDetail, Database, GameRecord, InvitationRecord, ParticipantRecord
from services.draw_service import count_repeated_pairs, generate_draw
from utils.dates import format_date_ru, format_date_short_ru
from utils.locks import ActionLockManager
from utils.validators import escape_html

if TYPE_CHECKING:
    from services.scheduler_service import ReminderScheduler


logger = logging.getLogger(__name__)


STATUS_LABELS = {
    "open": "🟢 Идёт набор участников",
    "drawn": "🎲 Жеребьёвка проведена",
    "finished": "🏁 Игра завершена",
    "cancelled": "❌ Игра отменена",
}


@dataclass(frozen=True)
class FailedDelivery:
    telegram_id: int
    display_name: str
    username: str | None
    reason: str


@dataclass(frozen=True)
class DrawResult:
    game: GameRecord
    total_participants: int
    delivered_count: int
    repeated_pairs_count: int
    failed_deliveries: list[FailedDelivery] = field(default_factory=list)


@dataclass(frozen=True)
class ManualInviteResult:
    ok: bool
    dm_sent: bool
    message: str
    invitation: InvitationRecord | None = None


class GameService:
    """Бизнес-логика управления играми, участниками, приглашениями и жеребьёвкой."""

    def __init__(self, db: Database, locks: ActionLockManager) -> None:
        self.db = db
        self.locks = locks

    @staticmethod
    def build_invite_link(bot_username: str, game_code: str) -> str:
        return f"https://t.me/{bot_username}?start=game_{game_code}"

    @staticmethod
    def format_created_game_message(
        game: GameRecord,
        participant_count: int,
        invite_link: str,
    ) -> str:
        lines = ["🎄 <b>Игра успешно создана!</b>", ""]
        if game.title:
            lines.append(f"🏷 Название: <b>{escape_html(game.title)}</b>")
        lines.append(f"🎁 Бюджет: <b>{escape_html(game.budget_text)}</b>")
        lines.append(f"📅 Дата вручения: <b>{format_date_short_ru(game.gift_date)}</b>")
        lines.append(f"👥 Участников: <b>{participant_count}</b>")
        if game.description:
            lines.append(f"📝 Описание: {escape_html(game.description)}")
        lines.extend(
            [
                "",
                "Приглашайте друзей по ссылке:",
                f"<code>{escape_html(invite_link)}</code>",
            ]
        )
        return "\n".join(lines)

    @staticmethod
    def format_game_room(
        game: GameRecord,
        *,
        participant_count: int,
        pending_invites_count: int,
        is_organizer: bool,
        invite_link: str | None = None,
        own_participant: ParticipantRecord | None = None,
    ) -> str:
        status_label = STATUS_LABELS.get(game.status, game.status)
        if game.status == "open" and not game.is_registration_open:
            status_label = "🔒 Набор закрыт организатором"

        lines = [
            f"🎄 <b>{escape_html(game.title)}</b>",
            f"Статус: {status_label}",
            "",
            f"💰 Бюджет: <b>{escape_html(game.budget_text)}</b>",
            f"📅 Дата вручения: <b>{format_date_ru(game.gift_date)}</b>",
            f"👥 Участников: <b>{participant_count}</b>",
        ]
        if is_organizer and pending_invites_count > 0 and game.status == "open":
            lines.append(f"⏳ Ожидают подтверждения: <b>{pending_invites_count}</b>")
        if game.description:
            lines.append(f"📝 Описание: {escape_html(game.description)}")

        if own_participant is not None:
            wish = (
                escape_html(own_participant.wishlist)
                if own_participant.wishlist
                else "<i>не указано</i>"
            )
            lines.extend(
                [
                    "",
                    f"🎅 Твоё имя в игре: <b>{escape_html(own_participant.display_name)}</b>",
                    f"🎁 Твоё пожелание: {wish}",
                ]
            )

        if is_organizer and game.status == "open" and invite_link:
            lines.extend(
                [
                    "",
                    "🔗 Пригласительная ссылка:",
                    f"<code>{escape_html(invite_link)}</code>",
                ]
            )

        return "\n".join(lines)

    @staticmethod
    def format_draw_dm(game: GameRecord, assignment: AssignmentDetail) -> str:
        wishlist_text = (
            f"«{escape_html(assignment.receiver_wishlist)}»."
            if assignment.receiver_wishlist
            else "Участник не указал пожелания."
        )
        username_hint = (
            f" (@{escape_html(assignment.receiver_username)})"
            if assignment.receiver_username
            else ""
        )
        return (
            f"🎄 <b>Жеребьёвка завершена!</b>\n"
            f"Игра: <b>{escape_html(game.title)}</b>\n\n"
            f"Ты стал Тайным Сантой для:\n\n"
            f"🎁 <b>{escape_html(assignment.receiver_name)}</b>{username_hint}\n\n"
            f"Пожелания получателя:\n"
            f"{wishlist_text}\n\n"
            f"💰 Бюджет: <b>{escape_html(game.budget_text)}</b>\n"
            f"📅 Дата вручения: <b>{format_date_short_ru(game.gift_date)}</b>\n\n"
            f"🤫 Не рассказывай никому, кому ты даришь подарок!"
        )

    @staticmethod
    def format_my_recipient(game: GameRecord, assignment: AssignmentDetail) -> str:
        wishlist_text = (
            f"«{escape_html(assignment.receiver_wishlist)}»."
            if assignment.receiver_wishlist
            else "Участник не указал пожелания."
        )
        username_hint = (
            f" (@{escape_html(assignment.receiver_username)})"
            if assignment.receiver_username
            else ""
        )
        return (
            f"🎅 <b>Твой получатель в игре «{escape_html(game.title)}»</b>\n\n"
            f"🎁 <b>{escape_html(assignment.receiver_name)}</b>{username_hint}\n\n"
            f"Пожелания получателя:\n"
            f"{wishlist_text}\n\n"
            f"💰 Бюджет: <b>{escape_html(game.budget_text)}</b>\n"
            f"📅 Дата вручения: <b>{format_date_ru(game.gift_date)}</b>\n\n"
            f"🤫 Храни это в секрете!"
        )

    async def get_organizer_pairings_text(self, game_id: int, requester_id: int) -> str:
        """
        Возвращает полную таблицу распределения строго для организатора.
        Для любых других пользователей выбрасывает PermissionError.
        """
        game = await self.db.get_game_by_id(game_id)
        if game is None:
            raise ValueError("Игра не найдена.")
        if game.creator_id != requester_id:
            raise PermissionError("Только организатор может просматривать таблицу распределения.")
        if game.status not in ("drawn", "finished"):
            raise ValueError("Жеребьёвка ещё не проведена.")

        assignments = await self.db.get_all_assignments(game_id)
        lines = [
            f"📊 <b>Таблица распределения — «{escape_html(game.title)}»</b>",
            f"<i>Видна только организатору</i>",
            "",
        ]
        for idx, item in enumerate(assignments, start=1):
            giver_tag = f" (@{escape_html(item.giver_username)})" if item.giver_username else ""
            recv_tag = f" (@{escape_html(item.receiver_username)})" if item.receiver_username else ""
            lines.append(
                f"{idx}. 🎅 <b>{escape_html(item.giver_name)}</b>{giver_tag} "
                f"➜ 🎁 <b>{escape_html(item.receiver_name)}</b>{recv_tag}"
            )
            if item.receiver_wishlist:
                lines.append(f"    <i>Пожелание получателя: {escape_html(item.receiver_wishlist)}</i>")

        return "\n".join(lines)

    async def get_recipient_for_user(
        self, game_id: int, requester_id: int
    ) -> tuple[GameRecord, AssignmentDetail]:
        """Безопасная выдача получателя: возвращает строго пару, где giver == requester_id."""
        game = await self.db.get_game_by_id(game_id)
        if game is None:
            raise ValueError("Игра не найдена.")
        if game.status not in ("drawn", "finished"):
            raise ValueError("Жеребьёвка ещё не проведена.")

        assignment = await self.db.get_assignment_for_giver(game_id, requester_id)
        if assignment is None:
            raise PermissionError("Вы не участвуете в жеребьёвке этой игры.")
        return game, assignment

    async def run_draw(
        self,
        *,
        game_id: int,
        requester_id: int,
        bot: Bot,
        scheduler: ReminderScheduler | None = None,
    ) -> DrawResult:
        """Проводит жеребьёвку, сохраняет результаты в БД и рассылает личные сообщения."""
        lock = self.locks.get_lock(f"draw:{game_id}")
        async with lock:
            game = await self.db.get_game_by_id(game_id)
            if game is None:
                raise ValueError("Игра не найдена.")
            if game.creator_id != requester_id:
                raise PermissionError("Только организатор может запустить жеребьёвку.")
            if game.status != "open":
                raise ValueError("Жеребьёвка уже была проведена или игра закрыта.")

            participants = await self.db.get_participants(game_id)
            if len(participants) < 3:
                raise ValueError(
                    f"Недостаточно участников для жеребьёвки: сейчас {len(participants)}, "
                    f"а нужно минимум 3."
                )

            participant_ids = [p.telegram_id for p in participants]
            historical_pairs = await self.db.get_historical_pairs(
                participant_ids, exclude_game_id=game_id
            )
            pairs = generate_draw(participant_ids, forbidden_pairs=historical_pairs)
            repeated_count = count_repeated_pairs(pairs, historical_pairs)

            await self.db.save_draw_assignments(game_id, pairs)

            updated_game = await self.db.get_game_by_id(game_id)
            assert updated_game is not None
            assignments = await self.db.get_all_assignments(game_id)

            delivered = 0
            failed: list[FailedDelivery] = []
            dm_keyboard = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="🎁 Мой получатель",
                            callback_data=f"game:my_recipient:{game_id}",
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            text="🎄 Открыть игру",
                            callback_data=f"game:open:{game_id}",
                        )
                    ],
                ]
            )

            for assignment in assignments:
                text = self.format_draw_dm(updated_game, assignment)
                try:
                    await bot.send_message(
                        chat_id=assignment.giver_telegram_id,
                        text=text,
                        reply_markup=dm_keyboard,
                    )
                    delivered += 1
                except TelegramForbiddenError:
                    failed.append(
                        FailedDelivery(
                            telegram_id=assignment.giver_telegram_id,
                            display_name=assignment.giver_name,
                            username=assignment.giver_username,
                            reason="бот заблокирован или пользователь не запускал бота",
                        )
                    )
                except (TelegramBadRequest, TelegramAPIError) as exc:
                    logger.warning(
                        "Ошибка отправки результата жеребьёвки пользователю %s: %s",
                        assignment.giver_telegram_id,
                        exc,
                    )
                    failed.append(
                        FailedDelivery(
                            telegram_id=assignment.giver_telegram_id,
                            display_name=assignment.giver_name,
                            username=assignment.giver_username,
                            reason="Telegram не позволил доставить личное сообщение",
                        )
                    )

            # Уведомляем организатора об ошибках доставки (п. 12.5 ТЗ)
            if failed:
                err_lines = [
                    f"⚠️ <b>Не всем участникам удалось доставить результат жеребьёвки</b>",
                    f"Игра: <b>{escape_html(updated_game.title)}</b>",
                    "",
                    "Не удалось отправить личное сообщение:",
                ]
                for item in failed:
                    uname = f" (@{escape_html(item.username)})" if item.username else ""
                    err_lines.append(
                        f"• <b>{escape_html(item.display_name)}</b>{uname} "
                        f"(ID: <code>{item.telegram_id}</code>) — {escape_html(item.reason)}"
                    )
                err_lines.extend(
                    [
                        "",
                        "Попросите их открыть бота и нажать /start — после этого они смогут "
                        "посмотреть своего получателя через кнопку «🎁 Мой получатель».",
                    ]
                )
                try:
                    await bot.send_message(chat_id=updated_game.creator_id, text="\n".join(err_lines))
                except TelegramAPIError as exc:
                    logger.error(
                        "Не удалось уведомить организатора %s об ошибках доставки: %s",
                        updated_game.creator_id,
                        exc,
                    )

            if scheduler is not None:
                await scheduler.schedule_game_reminders(updated_game)

            return DrawResult(
                game=updated_game,
                total_participants=len(assignments),
                delivered_count=delivered,
                repeated_pairs_count=repeated_count,
                failed_deliveries=failed,
            )

    async def invite_participant_manually(
        self,
        *,
        game_id: int,
        organizer_id: int,
        bot: Bot,
        bot_username: str,
        username: str | None = None,
        telegram_id: int | None = None,
    ) -> ManualInviteResult:
        """
        Отправляет приглашение участнику по username или Telegram ID.
        Участник НЕ добавляется в игру без собственного подтверждения.
        """
        game = await self.db.get_game_by_id(game_id)
        if game is None:
            return ManualInviteResult(False, False, "❌ Игра не найдена.")
        if game.creator_id != organizer_id:
            return ManualInviteResult(False, False, "⛔ Только организатор может добавлять участников.")
        if game.status != "open":
            return ManualInviteResult(
                False,
                False,
                "❌ После запуска жеребьёвки или закрытия игры нельзя добавлять участников.",
            )

        norm_username = username.lower().lstrip("@") if username else None
        target_tid = telegram_id
        user_record = None

        if target_tid is not None:
            user_record = await self.db.get_user_by_id(target_tid)
            if user_record and user_record.username:
                norm_username = user_record.username
        elif norm_username:
            user_record = await self.db.get_user_by_username(norm_username)
            if user_record is not None:
                target_tid = user_record.telegram_id

        if target_tid is not None and target_tid == organizer_id:
            return ManualInviteResult(False, False, "🎅 Вы уже участвуете в этой игре как организатор.")

        if target_tid is not None:
            existing = await self.db.get_participant(game_id, target_tid)
            if existing is not None:
                return ManualInviteResult(
                    False,
                    False,
                    f"ℹ️ Пользователь <b>{escape_html(existing.display_name)}</b> уже участвует в игре.",
                )

        if await self.db.has_pending_invitation(
            game_id, target_telegram_id=target_tid, target_username=norm_username
        ):
            return ManualInviteResult(
                False,
                False,
                "⏳ Этому пользователю уже отправлено приглашение. Ожидаем его подтверждения.",
            )

        invite_link = self.build_invite_link(bot_username, game.game_code)

        # Если пользователь не запускал бота и его Telegram ID неизвестен — объясняем, что нужен /start
        if target_tid is None:
            inv = await self.db.create_invitation(
                game_id=game_id,
                invited_by=organizer_id,
                target_telegram_id=None,
                target_username=norm_username,
            )
            msg = (
                f"⚠️ Пользователь <b>@{escape_html(norm_username)}</b> ещё не запускал бота.\n\n"
                f"Чтобы бот мог отправлять ему личные сообщения, ему нужно открыть "
                f"@{escape_html(bot_username)} и нажать <b>/start</b>.\n\n"
                f"Приглашение сохранено со статусом <i>«Ожидает подтверждения»</i> — "
                f"как только он запустит бота, приглашение появится автоматически. "
                f"Либо отправьте ему прямую ссылку:\n"
                f"<code>{escape_html(invite_link)}</code>"
            )
            return ManualInviteResult(True, False, msg, invitation=inv)

        inv = await self.db.create_invitation(
            game_id=game_id,
            invited_by=organizer_id,
            target_telegram_id=target_tid,
            target_username=norm_username,
        )

        organizer_user = await self.db.get_user_by_id(organizer_id)
        organizer_name = organizer_user.full_name if organizer_user else "Организатор"

        invite_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="✅ Принять приглашение",
                        callback_data=f"inv:accept:{inv.id}",
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="❌ Отклонить",
                        callback_data=f"inv:decline:{inv.id}",
                    )
                ],
            ]
        )

        invite_text = (
            f"🎅 <b>Тебя пригласили в игру «Тайный Санта»!</b>\n\n"
            f"🎄 Игра: <b>{escape_html(game.title)}</b>\n"
            f"👤 Организатор: <b>{escape_html(organizer_name)}</b>\n"
            f"💰 Бюджет: <b>{escape_html(game.budget_text)}</b>\n"
            f"📅 Дата вручения: <b>{format_date_ru(game.gift_date)}</b>\n"
        )
        if game.description:
            invite_text += f"📝 Описание: {escape_html(game.description)}\n"
        invite_text += "\nПодтверди участие кнопкой ниже:"

        try:
            await bot.send_message(
                chat_id=target_tid,
                text=invite_text,
                reply_markup=invite_kb,
            )
            target_label = f"@{escape_html(norm_username)}" if norm_username else f"ID <code>{target_tid}</code>"
            return ManualInviteResult(
                True,
                True,
                f"📨 Приглашение отправлено пользователю {target_label}!\n\n"
                f"Он появится среди подтверждённых участников, как только нажмёт "
                f"<b>«✅ Принять приглашение»</b>.",
                invitation=inv,
            )
        except (TelegramForbiddenError, TelegramBadRequest, TelegramAPIError):
            target_label = f"@{escape_html(norm_username)}" if norm_username else f"ID <code>{target_tid}</code>"
            msg = (
                f"⚠️ Не удалось написать пользователю {target_label} — "
                f"он ещё не запускал бота или заблокировал его.\n\n"
                f"Попросите его открыть @{escape_html(bot_username)} и нажать <b>/start</b>, "
                f"чтобы получать личные сообщения.\n\n"
                f"Приглашение сохранено (<i>«Ожидает подтверждения»</i>) и появится у него при запуске бота. "
                f"Также можно отправить ссылку напрямую:\n"
                f"<code>{escape_html(invite_link)}</code>"
            )
            return ManualInviteResult(True, False, msg, invitation=inv)

    async def notify_organizer_joined(
        self,
        bot: Bot,
        game: GameRecord,
        participant: ParticipantRecord,
        total_count: int,
    ) -> None:
        if participant.telegram_id == game.creator_id:
            return
        wish_line = (
            f"\n🎁 Пожелание: {escape_html(participant.wishlist)}"
            if participant.wishlist
            else ""
        )
        text = (
            f"🎄 <b>Новый участник в игре «{escape_html(game.title)}»!</b>\n\n"
            f"👤 Имя: <b>{escape_html(participant.display_name)}</b>"
            f"{wish_line}\n"
            f"👥 Всего участников: <b>{total_count}</b>"
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🎄 Открыть игру",
                        callback_data=f"game:open:{game.id}",
                    )
                ]
            ]
        )
        try:
            await bot.send_message(chat_id=game.creator_id, text=text, reply_markup=kb)
        except TelegramAPIError as exc:
            logger.warning(
                "Не удалось уведомить организатора %s о новом участнике: %s",
                game.creator_id,
                exc,
            )

    async def notify_game_cancelled(
        self,
        bot: Bot,
        game: GameRecord,
        participants: list[ParticipantRecord],
    ) -> None:
        text = (
            f"❌ <b>Игра «{escape_html(game.title)}» отменена организатором.</b>\n\n"
            f"Жеребьёвка проводиться не будет."
        )
        for p in participants:
            if p.telegram_id == game.creator_id:
                continue
            try:
                await bot.send_message(chat_id=p.telegram_id, text=text)
            except TelegramAPIError as exc:
                logger.warning(
                    "Не удалось уведомить участника %s об отмене игры %s: %s",
                    p.telegram_id,
                    game.id,
                    exc,
                )
