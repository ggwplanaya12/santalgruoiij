from __future__ import annotations

import re
from datetime import date, datetime
from zoneinfo import ZoneInfo


MONTHS_GENITIVE = {
    1: "января",
    2: "февраля",
    3: "марта",
    4: "апреля",
    5: "мая",
    6: "июня",
    7: "июля",
    8: "августа",
    9: "сентября",
    10: "октября",
    11: "ноября",
    12: "декабря",
}

MONTH_NAME_TO_NUM = {
    "янв": 1,
    "январь": 1,
    "января": 1,
    "фев": 2,
    "февраль": 2,
    "февраля": 2,
    "мар": 3,
    "март": 3,
    "марта": 3,
    "апр": 4,
    "апрель": 4,
    "апреля": 4,
    "май": 5,
    "мая": 5,
    "июн": 6,
    "июнь": 6,
    "июня": 6,
    "июл": 7,
    "июль": 7,
    "июля": 7,
    "авг": 8,
    "август": 8,
    "августа": 8,
    "сен": 9,
    "сент": 9,
    "сентябрь": 9,
    "сентября": 9,
    "окт": 10,
    "октябрь": 10,
    "октября": 10,
    "ноя": 11,
    "нояб": 11,
    "ноябрь": 11,
    "ноября": 11,
    "дек": 12,
    "декабрь": 12,
    "декабря": 12,
}

_NUMERIC_DATE_RE = re.compile(r"^(\d{1,2})[./-](\d{1,2})(?:[./-](\d{2,4}))?$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_WORD_DATE_RE = re.compile(r"^(\d{1,2})\s+([а-яё]+)(?:\s+(\d{4}))?(?:\s*г\.?)?$", re.IGNORECASE)


def today_in_tz(tz: ZoneInfo | None = None) -> date:
    if tz is not None:
        return datetime.now(tz).date()
    return date.today()


def parse_gift_date(
    raw: str,
    *,
    reference_date: date | None = None,
    tz: ZoneInfo | None = None,
) -> tuple[date | None, str | None]:
    """
    Парсит дату вручения подарков в форматах:
    - 25.12.2026 / 25.12 / 25/12/2026
    - 2026-12-25
    - 25 декабря / 25 декабря 2026
    Возвращает (date, None) при успехе или (None, error_message) при ошибке.
    """
    text = " ".join(raw.strip().split())
    if not text:
        return None, "Дата не может быть пустой."

    today = reference_date or today_in_tz(tz)

    parsed_date: date | None = None
    explicit_year = False

    iso_match = _ISO_DATE_RE.match(text)
    if iso_match:
        year, month, day = map(int, iso_match.groups())
        explicit_year = True
        try:
            parsed_date = date(year, month, day)
        except ValueError:
            return None, "Такой даты не существует в календаре. Проверьте день и месяц."

    if parsed_date is None:
        num_match = _NUMERIC_DATE_RE.match(text)
        if num_match:
            day = int(num_match.group(1))
            month = int(num_match.group(2))
            year_str = num_match.group(3)
            if year_str is not None:
                explicit_year = True
                year = int(year_str)
                if year < 100:
                    year += 2000
            else:
                year = today.year
            try:
                parsed_date = date(year, month, day)
            except ValueError:
                return None, "Такой даты не существует в календаре. Проверьте день и месяц."

    if parsed_date is None:
        word_match = _WORD_DATE_RE.match(text)
        if word_match:
            day = int(word_match.group(1))
            month_word = word_match.group(2).lower().replace("ё", "е")
            month = MONTH_NAME_TO_NUM.get(month_word)
            if month is None:
                return (
                    None,
                    "Не удалось распознать месяц. Пример формата: <code>25 декабря</code> или <code>25.12.2026</code>.",
                )
            year_str = word_match.group(3)
            if year_str is not None:
                explicit_year = True
                year = int(year_str)
            else:
                year = today.year
            try:
                parsed_date = date(year, month, day)
            except ValueError:
                return None, "Такой даты не существует в календаре. Проверьте день и месяц."

    if parsed_date is None:
        return (
            None,
            "Неверный формат даты. Введите дату, например: <code>25 декабря</code>, "
            "<code>25.12</code> или <code>25.12.2026</code>.",
        )

    # Если год не указан и дата в текущем году уже прошла, переносим на следующий год
    if not explicit_year and parsed_date < today:
        try:
            parsed_date = date(today.year + 1, parsed_date.month, parsed_date.day)
        except ValueError:
            # Например, 29 февраля в невисокосном году
            return None, "Укажите год явно для этой даты (например, 29.02.2028)."

    if parsed_date < today:
        return None, "Дата вручения не может быть в прошлом. Укажите сегодняшнюю или будущую дату."

    if parsed_date.year > today.year + 5:
        return None, "Слишком далёкая дата. Укажите дату в пределах ближайших 5 лет."

    return parsed_date, None


def format_date_ru(value: date | str) -> str:
    """Форматирует дату вида '25 декабря 2026'."""
    d = date.fromisoformat(value) if isinstance(value, str) else value
    month_name = MONTHS_GENITIVE[d.month]
    return f"{d.day} {month_name} {d.year}"


def format_date_short_ru(value: date | str, reference_year: int | None = None) -> str:
    """Форматирует дату вида '25 декабря' (добавляя год, если отличается от текущего)."""
    d = date.fromisoformat(value) if isinstance(value, str) else value
    month_name = MONTHS_GENITIVE[d.month]
    cur_year = reference_year if reference_year is not None else date.today().year
    if d.year == cur_year:
        return f"{d.day} {month_name}"
    return f"{d.day} {month_name} {d.year}"
