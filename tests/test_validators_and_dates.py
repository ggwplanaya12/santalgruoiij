from __future__ import annotations

from datetime import date
from pathlib import Path

from setup import is_configured, is_valid_token, write_env_file
from utils.dates import format_date_ru, format_date_short_ru, parse_gift_date
from utils.validators import parse_budget, parse_telegram_id, parse_username


def test_parse_budget_variants() -> None:
    b1, err1 = parse_budget("1500")
    assert err1 is None and b1 is not None
    assert (b1.budget_min, b1.budget_max, b1.display) == (1500, 1500, "1 500 ₽")

    b2, err2 = parse_budget("от 500 до 3000 ₽")
    assert err2 is None and b2 is not None
    assert (b2.budget_min, b2.budget_max, b2.display) == (500, 3000, "от 500 до 3 000 ₽")

    b3, err3 = parse_budget("500-3000")
    assert err3 is None and b3 is not None
    assert b3.budget_min == 500 and b3.budget_max == 3000

    b4, err4 = parse_budget("до 2000 руб")
    assert err4 is None and b4 is not None
    assert b4.display == "до 2 000 ₽"

    bad, err_bad = parse_budget("3000-500")
    assert bad is None and err_bad is not None

    bad2, err_bad2 = parse_budget("бесплатно")
    assert bad2 is None and err_bad2 is not None


def test_parse_gift_date() -> None:
    ref = date(2026, 12, 7)

    d1, err1 = parse_gift_date("25 декабря", reference_date=ref)
    assert err1 is None and d1 == date(2026, 12, 25)

    d2, err2 = parse_gift_date("25.12.2026", reference_date=ref)
    assert err2 is None and d2 == date(2026, 12, 25)

    # Дата без года, уже прошедшая в этом году -> переносится на следующий год
    d3, err3 = parse_gift_date("15 января", reference_date=ref)
    assert err3 is None and d3 == date(2027, 1, 15)

    # Явная дата в прошлом -> ошибка
    d4, err4 = parse_gift_date("01.12.2026", reference_date=ref)
    assert d4 is None and err4 is not None

    assert format_date_ru(date(2026, 12, 25)) == "25 декабря 2026"
    assert format_date_short_ru(date(2026, 12, 25), reference_year=2026) == "25 декабря"
    assert format_date_short_ru(date(2027, 1, 15), reference_year=2026) == "15 января 2027"


def test_parse_username_and_telegram_id() -> None:
    u1, e1 = parse_username("@Alex_Santa")
    assert e1 is None and u1 == "alex_santa"

    u2, e2 = parse_username("https://t.me/Ivan123")
    assert e2 is None and u2 == "ivan123"

    u_bad, e_bad = parse_username("ab")
    assert u_bad is None and e_bad is not None

    tid, et = parse_telegram_id("123456789")
    assert et is None and tid == 123456789

    tid_bad, et_bad = parse_telegram_id("abc123")
    assert tid_bad is None and et_bad is not None


def test_setup_token_validation_and_env_write(tmp_path: Path) -> None:
    assert is_valid_token("123456789:AAExampleTokenReplaceMeWithRealBotToken") is False
    assert is_valid_token("bad_token") is False
    assert is_valid_token("7123456789:AAF_1234567890abcdefghijklmnopqrs") is True

    env_file = tmp_path / ".env"
    assert is_configured(env_file) is False

    write_env_file(
        bot_token="7123456789:AAF_1234567890abcdefghijklmnopqrs",
        timezone_name="Europe/Moscow",
        reminder_hour=10,
        path=env_file,
    )
    assert is_configured(env_file) is True
