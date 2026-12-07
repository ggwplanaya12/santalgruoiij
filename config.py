from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Config:
    bot_token: str
    database_path: Path
    timezone_name: str
    timezone: ZoneInfo
    reminder_hour: int
    log_level: str


def load_config(env_path: Path | None = None) -> Config:
    load_dotenv(dotenv_path=env_path or (BASE_DIR / ".env"))

    bot_token = (
        os.getenv("BOT_TOKEN")
        or os.getenv("TOKEN")
        or os.getenv("TELEGRAM_BOT_TOKEN")
        or os.getenv("TG_BOT_TOKEN")
        or ""
    ).strip()
    if not bot_token or "AAExampleToken" in bot_token or "ВАШ_ТОКЕН" in bot_token:
        raise ValueError(
            "Токен BOT_TOKEN не настроен. "
            "Запустите start_bot.bat (или change_token.bat) и вставьте токен из @BotFather."
        )

    raw_db_path = os.getenv("DATABASE_PATH", "data/secret_santa.db").strip() or "data/secret_santa.db"
    db_path = Path(raw_db_path)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    timezone_name = os.getenv("TIMEZONE", "Europe/Moscow").strip() or "Europe/Moscow"
    try:
        tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        timezone_name = "UTC"
        tz = ZoneInfo("UTC")

    raw_hour = os.getenv("REMINDER_HOUR", "10").strip()
    try:
        reminder_hour = int(raw_hour)
        if not 0 <= reminder_hour <= 23:
            reminder_hour = 10
    except ValueError:
        reminder_hour = 10

    log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO"

    return Config(
        bot_token=bot_token,
        database_path=db_path,
        timezone_name=timezone_name,
        timezone=tz,
        reminder_hour=reminder_hour,
        log_level=log_level,
    )
