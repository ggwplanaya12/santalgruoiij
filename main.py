from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, ErrorEvent

from config import Config, load_config
from database import Database
from handlers import get_root_router
from services import GameService, ReminderScheduler
from utils.locks import ActionLockManager, CallbackCooldownMiddleware


logger = logging.getLogger(__name__)


def setup_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        stream=sys.stdout,
    )
    logging.getLogger("apscheduler").setLevel(logging.WARNING)


async def on_error(event: ErrorEvent) -> bool:
    logger.exception("Необработанное исключение при обработке апдейта: %s", event.exception)
    update = event.update
    try:
        if update.callback_query is not None:
            await update.callback_query.answer(
                "⚠️ Произошла ошибка. Попробуйте ещё раз чуть позже.",
                show_alert=True,
            )
        elif update.message is not None:
            await update.message.answer(
                "⚠️ Произошла непредвиденная ошибка. Попробуйте нажать /start и повторить действие."
            )
    except Exception:
        logger.debug("Не удалось отправить сообщение об ошибке пользователю.", exc_info=True)
    return True


def create_dispatcher(
    *,
    config: Config,
    db: Database,
    game_service: GameService,
    scheduler: ReminderScheduler,
) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp.callback_query.middleware(CallbackCooldownMiddleware(cooldown_seconds=0.6))
    dp.errors.register(on_error)
    dp.include_router(get_root_router())

    # Внедрение зависимостей для обработчиков aiogram 3
    dp["config"] = config
    dp["db"] = db
    dp["game_service"] = game_service
    dp["scheduler"] = scheduler
    return dp


async def run_bot() -> None:
    config = load_config()
    setup_logging(config.log_level)

    db = Database(config.database_path)
    await db.init()

    locks = ActionLockManager()
    game_service = GameService(db=db, locks=locks)

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    scheduler = ReminderScheduler(bot=bot, db=db, config=config, locks=locks)
    dp = create_dispatcher(
        config=config,
        db=db,
        game_service=game_service,
        scheduler=scheduler,
    )

    try:
        await bot.set_my_commands(
            [BotCommand(command="start", description="🎅 Главное меню «Тайного Санты»")]
        )
        me = await bot.get_me()
        logger.info("Бот запущен: @%s (ID: %s)", me.username, me.id)

        await scheduler.start()
        await bot.delete_webhook(drop_pending_updates=False)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        scheduler.shutdown()
        await db.close()
        await bot.session.close()
        logger.info("Бот корректно остановлен.")


def main() -> None:
    print("Запускаю бота «Тайный Санта»... Для остановки нажмите Ctrl+C или закройте окно.\n")
    try:
        asyncio.run(run_bot())
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
