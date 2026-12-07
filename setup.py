from __future__ import annotations

import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

_TOKEN_RE = re.compile(r"^\d{6,15}:[A-Za-z0-9_-]{25,}$")
_PLACEHOLDER_MARKERS = ("AAExampleToken", "ReplaceMe", "ВАШ_ТОКЕН", "YOUR_TOKEN")


def read_env_map(path: Path) -> dict[str, str]:
    data: dict[str, str] = {}
    if not path.exists():
        return data
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def is_valid_token(token: str) -> bool:
    if not token:
        return False
    if any(marker in token for marker in _PLACEHOLDER_MARKERS):
        return False
    return bool(_TOKEN_RE.match(token))


def is_configured(path: Path = ENV_PATH) -> bool:
    env = read_env_map(path)
    return is_valid_token(env.get("BOT_TOKEN", ""))


def write_env_file(
    *,
    bot_token: str,
    timezone_name: str = "Europe/Moscow",
    reminder_hour: int = 10,
    database_path: str = "data/secret_santa.db",
    log_level: str = "INFO",
    path: Path = ENV_PATH,
) -> None:
    content = (
        "# Настройки Telegram-бота «Тайный Санта»\n"
        f"BOT_TOKEN={bot_token}\n"
        f"DATABASE_PATH={database_path}\n"
        f"TIMEZONE={timezone_name}\n"
        f"REMINDER_HOUR={reminder_hour}\n"
        f"LOG_LEVEL={log_level}\n"
    )
    path.write_text(content, encoding="utf-8")


def run_wizard(*, force: bool = False) -> int:
    if not force and is_configured():
        return 0

    existing = read_env_map(ENV_PATH)
    cur_tz = existing.get("TIMEZONE", "Europe/Moscow") or "Europe/Moscow"
    cur_hour = existing.get("REMINDER_HOUR", "10") or "10"

    print()
    print("==============================================")
    print("   Настройка Telegram-бота «Тайный Санта»")
    print("==============================================")
    print()
    print("Как получить токен (занимает 30 секунд):")
    print("  1. Откройте @BotFather в Telegram")
    print("  2. Отправьте команду /newbot")
    print("  3. Введите имя и username бота")
    print("  4. Скопируйте выданный токен и вставьте ниже")
    print()

    while True:
        try:
            token = input("Вставьте BOT_TOKEN из @BotFather: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nНастройка отменена.")
            return 1

        if is_valid_token(token):
            break
        print(
            "Ошибка: токен выглядит некорректно. "
            "Он должен быть вида 1234567890:AAF... (без пробелов)."
        )

    try:
        tz_input = input(f"Часовой пояс [Enter = {cur_tz}]: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nНастройка отменена.")
        return 1

    tz_name = tz_input or cur_tz
    try:
        ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        print(f"Часовой пояс «{tz_name}» не найден, использую {cur_tz}.")
        tz_name = cur_tz

    try:
        hour_input = input(f"Во сколько отправлять напоминания (0-23) [Enter = {cur_hour}]: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nНастройка отменена.")
        return 1

    try:
        reminder_hour = int(hour_input) if hour_input else int(cur_hour)
        if not 0 <= reminder_hour <= 23:
            reminder_hour = 10
    except ValueError:
        reminder_hour = 10

    write_env_file(
        bot_token=token,
        timezone_name=tz_name,
        reminder_hour=reminder_hour,
        database_path=existing.get("DATABASE_PATH", "data/secret_santa.db") or "data/secret_santa.db",
        log_level=existing.get("LOG_LEVEL", "INFO") or "INFO",
    )

    print()
    print(f"Готово! Настройки сохранены в {ENV_PATH}")
    print()
    return 0


def main() -> None:
    force = "--force" in sys.argv
    code = run_wizard(force=force)
    sys.exit(code)


if __name__ == "__main__":
    main()
