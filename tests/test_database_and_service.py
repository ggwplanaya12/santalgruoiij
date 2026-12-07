from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendMessage

from config import Config
from database import Database
from services import GameService, ReminderScheduler
from utils.locks import ActionLockManager


class FakeBot:
    def __init__(self, *, blocked_ids: set[int] | None = None) -> None:
        self.blocked_ids = blocked_ids or set()
        self.sent_messages: list[tuple[int, str]] = []

    async def send_message(self, chat_id: int, text: str, **kwargs) -> None:
        if chat_id in self.blocked_ids:
            raise TelegramForbiddenError(
                method=SendMessage(chat_id=chat_id, text=text),
                message="Forbidden: bot was blocked by the user",
            )
        self.sent_messages.append((chat_id, text))


@pytest.fixture
async def db(tmp_path: Path) -> Database:
    database = Database(tmp_path / "test_santa.db")
    await database.init()
    yield database
    await database.close()


async def test_full_game_lifecycle_and_access_control(db: Database) -> None:
    locks = ActionLockManager()
    service = GameService(db=db, locks=locks)

    await db.upsert_user(101, "org_user", "Ольга", "Иванова")
    await db.upsert_user(202, "alex_user", "Алексей", "")
    await db.upsert_user(303, "maria_user", "Мария", "")

    game = await db.create_game(
        creator_id=101,
        title="Офисный Санта",
        budget_text="1 500 ₽",
        budget_min=1500,
        budget_max=1500,
        gift_date="2026-12-25",
        description="Встречаемся в 18:00",
        creator_display_name="Ольга",
    )

    # Организатор автоматически в списке участников
    assert await db.count_participants(game.id) == 1

    # Нельзя запустить жеребьёвку при < 3 участниках
    bot = FakeBot()
    with pytest.raises(ValueError, match="минимум 3"):
        await service.run_draw(game_id=game.id, requester_id=101, bot=bot)  # type: ignore[arg-type]

    # Присоединяются участники
    await db.add_participant(game.id, 202, "Алексей", "Люблю гаджеты", username="alex_user")
    await db.add_participant(game.id, 303, "Мария", "Книги и чай", username="maria_user")

    # Повторное вступление запрещено
    with pytest.raises(ValueError, match="уже участвуете"):
        await db.add_participant(game.id, 202, "Алексей 2", "")

    # Обычный участник не может запускать жеребьёвку
    with pytest.raises(PermissionError):
        await service.run_draw(game_id=game.id, requester_id=202, bot=bot)  # type: ignore[arg-type]

    # Запускаем жеребьёвку от имени организатора
    draw_res = await service.run_draw(game_id=game.id, requester_id=101, bot=bot)  # type: ignore[arg-type]
    assert draw_res.total_participants == 3
    assert draw_res.delivered_count == 3
    assert len(draw_res.failed_deliveries) == 0
    assert len(bot.sent_messages) == 3

    # Повторный запуск жеребьёвки невозможен
    with pytest.raises(ValueError, match="уже была проведена"):
        await service.run_draw(game_id=game.id, requester_id=101, bot=bot)  # type: ignore[arg-type]

    # Нельзя добавить или удалить участника после жеребьёвки
    with pytest.raises(ValueError):
        await db.add_participant(game.id, 404, "Опоздавший", "")
    assert await db.remove_participant(game.id, 202) is False

    # Организатор видит полную таблицу распределения
    table_text = await service.get_organizer_pairings_text(game.id, 101)
    assert "Таблица распределения" in table_text

    # Обычный участник НЕ может видеть полную таблицу
    with pytest.raises(PermissionError):
        await service.get_organizer_pairings_text(game.id, 202)

    # Каждый участник видит строго своего получателя (и не себя)
    for uid in (101, 202, 303):
        _, assignment = await service.get_recipient_for_user(game.id, uid)
        assert assignment.giver_telegram_id == uid
        assert assignment.receiver_telegram_id != uid


async def test_manual_invitation_requires_confirmation_and_handles_unstarted_users(
    db: Database,
) -> None:
    locks = ActionLockManager()
    service = GameService(db=db, locks=locks)

    await db.upsert_user(101, "org", "Ольга")
    await db.upsert_user(202, "known_friend", "Иван")

    game = await db.create_game(
        creator_id=101,
        title="Друзья",
        budget_text="1 000 ₽",
        budget_min=1000,
        budget_max=1000,
        gift_date="2026-12-25",
        description="",
        creator_display_name="Ольга",
    )

    bot = FakeBot(blocked_ids={999})

    # 1. Приглашение по неизвестному username (не запускал бота)
    res_unknown = await service.invite_participant_manually(
        game_id=game.id,
        organizer_id=101,
        bot=bot,  # type: ignore[arg-type]
        bot_username="santa_test_bot",
        username="never_started",
    )
    assert res_unknown.ok is True
    assert res_unknown.dm_sent is False
    assert "/start" in res_unknown.message
    # НЕ добавлен в participants без подтверждения!
    assert await db.count_participants(game.id) == 1

    # 2. Приглашение по ID заблокировавшего бота пользователя
    res_blocked = await service.invite_participant_manually(
        game_id=game.id,
        organizer_id=101,
        bot=bot,  # type: ignore[arg-type]
        bot_username="santa_test_bot",
        telegram_id=999,
    )
    assert res_blocked.ok is True
    assert res_blocked.dm_sent is False
    assert "/start" in res_blocked.message
    assert await db.count_participants(game.id) == 1

    # 3. Приглашение известному пользователю -> уходит DM, но в participants он попадёт только после подтверждения
    res_known = await service.invite_participant_manually(
        game_id=game.id,
        organizer_id=101,
        bot=bot,  # type: ignore[arg-type]
        bot_username="santa_test_bot",
        username="known_friend",
    )
    assert res_known.ok is True
    assert res_known.dm_sent is True
    assert any(chat_id == 202 for chat_id, _ in bot.sent_messages)
    assert await db.count_participants(game.id) == 1

    # Когда пользователь нажимает /start, бот находит его ожидающее приглашение по username
    pending_for_unstarted = await db.get_pending_invitations_for_user(555, "never_started")
    assert len(pending_for_unstarted) == 1


async def test_failed_dm_notifies_organizer_and_concurrent_draw_is_safe(db: Database) -> None:
    locks = ActionLockManager()
    service = GameService(db=db, locks=locks)

    await db.upsert_user(1, "org", "Орг")
    await db.upsert_user(2, "u2", "Петя")
    await db.upsert_user(3, "u3", "Вася")

    game = await db.create_game(
        creator_id=1,
        title="Тест доставки",
        budget_text="500 ₽",
        budget_min=500,
        budget_max=500,
        gift_date="2026-12-25",
        description="",
        creator_display_name="Орг",
    )
    await db.add_participant(game.id, 2, "Петя", "")
    await db.add_participant(game.id, 3, "Вася", "")

    # Пользователь 3 заблокировал бота
    bot = FakeBot(blocked_ids={3})

    # Пытаемся запустить жеребьёвку дважды конкурентно
    results = await asyncio.gather(
        service.run_draw(game_id=game.id, requester_id=1, bot=bot),  # type: ignore[arg-type]
        service.run_draw(game_id=game.id, requester_id=1, bot=bot),  # type: ignore[arg-type]
        return_exceptions=True,
    )
    successes = [r for r in results if not isinstance(r, Exception)]
    errors = [r for r in results if isinstance(r, Exception)]
    assert len(successes) == 1
    assert len(errors) == 1

    draw_res = successes[0]
    assert draw_res.delivered_count == 2
    assert len(draw_res.failed_deliveries) == 1
    assert draw_res.failed_deliveries[0].telegram_id == 3

    # Организатор (ID 1) получил уведомление об ошибке доставки пользователю 3
    org_messages = [txt for cid, txt in bot.sent_messages if cid == 1]
    assert any("Не всем участникам удалось доставить" in m and "Вася" in m for m in org_messages)


async def test_persistence_across_restart_and_reminders(tmp_path: Path) -> None:
    db_file = tmp_path / "persist.db"
    tz = ZoneInfo("Europe/Moscow")
    now = datetime.now(tz)
    target_date_3d = (now.date() + timedelta(days=3)).isoformat()

    db1 = Database(db_file)
    await db1.init()
    game = await db1.create_game(
        creator_id=10,
        title="Перезапуск",
        budget_text="1 000 ₽",
        budget_min=1000,
        budget_max=1000,
        gift_date=target_date_3d,
        description="",
        creator_display_name="Дед Мороз",
    )
    await db1.add_participant(game.id, 20, "Снегурочка", "Шарф")
    await db1.add_participant(game.id, 30, "Снеговик", "Морковка")
    await db1.save_draw_assignments(game.id, [(10, 20), (20, 30), (30, 10)])
    await db1.close()

    # Имитируем перезапуск бота — открываем ту же БД заново
    db2 = Database(db_file)
    await db2.init()
    reloaded = await db2.get_game_by_id(game.id)
    assert reloaded is not None
    assert reloaded.status == "drawn"
    assert len(await db2.get_all_assignments(game.id)) == 3

    # Проверяем отправку 3-дневного напоминания (ставим reminder_hour = 0, чтобы сработало сразу)
    config = Config(
        bot_token="test:token",
        database_path=db_file,
        timezone_name="Europe/Moscow",
        timezone=tz,
        reminder_hour=0,
        log_level="INFO",
    )
    bot = FakeBot()
    scheduler = ReminderScheduler(
        bot=bot,  # type: ignore[arg-type]
        db=db2,
        config=config,
        locks=ActionLockManager(),
    )
    await scheduler.sync_and_dispatch_due_reminders()
    assert len(bot.sent_messages) == 3
    assert all("3 дня" in txt for _, txt in bot.sent_messages)

    # Повторный прогон не шлёт дубликаты
    await scheduler.sync_and_dispatch_due_reminders()
    assert len(bot.sent_messages) == 3

    # Проверяем отправку напоминания в день вручения подарков (0d)
    game_today = await db2.create_game(
        creator_id=10,
        title="Сегодня праздник",
        budget_text="2 000 ₽",
        budget_min=2000,
        budget_max=2000,
        gift_date=now.date().isoformat(),
        description="",
        creator_display_name="Дед Мороз",
    )
    await db2.add_participant(game_today.id, 20, "Снегурочка", "Книга")
    await db2.add_participant(game_today.id, 30, "Снеговик", "")
    await db2.save_draw_assignments(game_today.id, [(10, 20), (20, 30), (30, 10)])

    bot_today = FakeBot()
    scheduler_today = ReminderScheduler(
        bot=bot_today,  # type: ignore[arg-type]
        db=db2,
        config=config,
        locks=ActionLockManager(),
    )
    await scheduler_today.start()
    try:
        assert len(bot_today.sent_messages) == 3
        assert all("Сегодня день вручения" in txt for _, txt in bot_today.sent_messages)
    finally:
        scheduler_today.shutdown()

    await db2.close()
