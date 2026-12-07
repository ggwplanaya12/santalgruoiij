from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Literal

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from config import Config
from database import Database, GameRecord
from utils.dates import format_date_ru
from utils.locks import ActionLockManager
from utils.validators import escape_html


logger = logging.getLogger(__name__)


class ReminderScheduler:
    """
    Планировщик напоминаний на базе APScheduler:
    - за 3 дня до даты вручения подарков;
    - в день вручения подарков.
    Состояние отправки хранится в SQLite, поэтому перезапуск бота не приводит
    ни к потере, ни к дублированию напоминаний.
    """

    def __init__(
        self,
        *,
        bot: Bot,
        db: Database,
        config: Config,
        locks: ActionLockManager,
    ) -> None:
        self.bot = bot
        self.db = db
        self.config = config
        self.locks = locks
        self.scheduler = AsyncIOScheduler(timezone=config.timezone)

    async def start(self) -> None:
        self.scheduler.add_job(
            self.sync_and_dispatch_due_reminders,
            trigger=IntervalTrigger(minutes=30, timezone=self.config.timezone),
            id="reminder_periodic_sync",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self.scheduler.start()
        await self.sync_and_dispatch_due_reminders()
        logger.info("Планировщик напоминаний запущен (таймзона: %s).", self.config.timezone_name)

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            logger.info("Планировщик напоминаний остановлен.")

    def _reminder_datetime(self, target_date: date) -> datetime:
        return datetime(
            year=target_date.year,
            month=target_date.month,
            day=target_date.day,
            hour=self.config.reminder_hour,
            minute=0,
            second=0,
            tzinfo=self.config.timezone,
        )

    async def sync_and_dispatch_due_reminders(self) -> None:
        """Восстанавливает задачи для всех активных игр и отправляет уже наступившие напоминания."""
        games = await self.db.get_games_pending_reminders()
        for game in games:
            await self.schedule_game_reminders(game)

    async def schedule_game_reminders(self, game: GameRecord) -> None:
        if game.status != "drawn":
            self.cancel_game_reminders(game.id)
            return

        now = datetime.now(self.config.timezone)
        today = now.date()
        gift_dt = date.fromisoformat(game.gift_date)

        # 1. Напоминание за 3 дня до вручения
        if not game.reminder_3d_sent:
            date_3d = gift_dt - timedelta(days=3)
            run_3d = self._reminder_datetime(date_3d)
            if today > date_3d:
                # Дата "за 3 дня" уже прошла (например, жеребьёвка была за 1-2 дня до вручения)
                await self.db.mark_reminder_sent(game.id, "3d")
            elif now >= run_3d:
                await self.send_game_reminder(game.id, "3d")
            else:
                self.scheduler.add_job(
                    self.send_game_reminder,
                    trigger=DateTrigger(run_date=run_3d, timezone=self.config.timezone),
                    args=[game.id, "3d"],
                    id=f"reminder_3d_game_{game.id}",
                    replace_existing=True,
                    misfire_grace_time=3600 * 6,
                )

        # 2. Напоминание в день вручения
        if not game.reminder_0d_sent:
            run_0d = self._reminder_datetime(gift_dt)
            if today > gift_dt:
                await self.db.mark_reminder_sent(game.id, "0d")
            elif now >= run_0d:
                await self.send_game_reminder(game.id, "0d")
            else:
                self.scheduler.add_job(
                    self.send_game_reminder,
                    trigger=DateTrigger(run_date=run_0d, timezone=self.config.timezone),
                    args=[game.id, "0d"],
                    id=f"reminder_0d_game_{game.id}",
                    replace_existing=True,
                    misfire_grace_time=3600 * 6,
                )

    def cancel_game_reminders(self, game_id: int) -> None:
        for job_id in (f"reminder_3d_game_{game_id}", f"reminder_0d_game_{game_id}"):
            job = self.scheduler.get_job(job_id)
            if job is not None:
                job.remove()

    async def send_game_reminder(
        self, game_id: int, reminder_kind: Literal["3d", "0d"]
    ) -> int:
        """Отправляет напоминания всем участникам игры. Возвращает число успешных отправок."""
        lock = self.locks.get_lock(f"reminder:{game_id}:{reminder_kind}")
        async with lock:
            game = await self.db.get_game_by_id(game_id)
            if game is None or game.status != "drawn":
                return 0
            if reminder_kind == "3d" and game.reminder_3d_sent:
                return 0
            if reminder_kind == "0d" and game.reminder_0d_sent:
                return 0

            assignments = await self.db.get_all_assignments(game_id)
            # Отмечаем отправку до/вместе с рассылкой, чтобы избежать дублирования при сбое сети
            await self.db.mark_reminder_sent(game_id, reminder_kind)

            date_str = format_date_ru(game.gift_date)
            title_escaped = escape_html(game.title)
            budget_escaped = escape_html(game.budget_text)
            sent_count = 0

            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="🎁 Мой получатель",
                            callback_data=f"game:my_recipient:{game.id}",
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            text="🎄 Открыть игру",
                            callback_data=f"game:open:{game.id}",
                        )
                    ],
                ]
            )

            for item in assignments:
                recipient_name = escape_html(item.receiver_name)
                wishlist_block = (
                    f"«{escape_html(item.receiver_wishlist)}»"
                    if item.receiver_wishlist
                    else "Не указаны."
                )

                if reminder_kind == "3d":
                    text = (
                        f"⏰ <b>Напоминание о «Тайном Санте»!</b>\n\n"
                        f"🎄 Игра: <b>{title_escaped}</b>\n"
                        f"До вручения подарков осталось всего <b>3 дня</b>!\n\n"
                        f"🎁 Твой получатель: <b>{recipient_name}</b>\n"
                        f"📝 Пожелания: {wishlist_block}\n"
                        f"💰 Бюджет: {budget_escaped}\n"
                        f"📅 Дата вручения: {date_str}\n\n"
                        f"❄️ Самое время подготовить и упаковать подарок!"
                    )
                else:
                    text = (
                        f"🎉 <b>Сегодня день вручения подарков!</b>\n\n"
                        f"🎄 Игра: <b>{title_escaped}</b>\n"
                        f"🎁 Твой получатель: <b>{recipient_name}</b>\n"
                        f"📝 Пожелания: {wishlist_block}\n"
                        f"💰 Бюджет: {budget_escaped}\n"
                        f"📅 Дата вручения: {date_str}\n\n"
                        f"🎅 С праздником и удачного вручения подарка!"
                    )

                try:
                    await self.bot.send_message(
                        chat_id=item.giver_telegram_id,
                        text=text,
                        reply_markup=kb,
                    )
                    sent_count += 1
                except (TelegramForbiddenError, TelegramBadRequest, TelegramAPIError) as exc:
                    logger.warning(
                        "Не удалось отправить напоминание (%s) пользователю %s по игре %s: %s",
                        reminder_kind,
                        item.giver_telegram_id,
                        game_id,
                        exc,
                    )

            logger.info(
                "Отправлены напоминания (%s) по игре #%s: %s/%s успешно.",
                reminder_kind,
                game_id,
                sent_count,
                len(assignments),
            )
            return sent_count
