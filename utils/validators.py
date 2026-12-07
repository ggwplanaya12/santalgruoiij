from __future__ import annotations

import html
import re
from dataclasses import dataclass


MIN_BUDGET = 1
MAX_BUDGET = 10_000_000

_USERNAME_RE = re.compile(r"^@?([A-Za-z][A-Za-z0-9_]{3,31})$")
_RANGE_RE = re.compile(
    r"^(?:от\s+)?(\d[\d\s]*)\s*(?:[-–—]|до)\s*(\d[\d\s]*)\s*(?:₽|р\.?|руб\.?|рублей)?$",
    re.IGNORECASE,
)
_SINGLE_BUDGET_RE = re.compile(
    r"^(?:до\s+)?(\d[\d\s]*)\s*(?:₽|р\.?|руб\.?|рублей)?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedBudget:
    budget_min: int
    budget_max: int
    display: str


def escape_html(text: str | None) -> str:
    return html.escape(text or "", quote=True)


def _format_rubles(amount: int) -> str:
    return f"{amount:,}".replace(",", " ")


def parse_budget(raw: str) -> tuple[ParsedBudget | None, str | None]:
    """
    Парсит бюджет в рублях:
    - '1500', '1500 ₽', '1 500 руб' -> 1500 ₽
    - 'до 1500' -> до 1500 ₽
    - '500-3000', 'от 500 до 3000 ₽' -> от 500 до 3000 ₽
    """
    text = " ".join(raw.strip().split())
    if not text:
        return None, "Укажите бюджет подарка в рублях."

    range_match = _RANGE_RE.match(text)
    if range_match:
        low = int(range_match.group(1).replace(" ", ""))
        high = int(range_match.group(2).replace(" ", ""))
        if low < MIN_BUDGET or high < MIN_BUDGET:
            return None, "Бюджет должен быть положительным числом."
        if low > MAX_BUDGET or high > MAX_BUDGET:
            return None, f"Максимальный допустимый бюджет — {_format_rubles(MAX_BUDGET)} ₽."
        if low > high:
            return None, "Минимальный бюджет не может быть больше максимального."
        if low == high:
            return ParsedBudget(low, high, f"{_format_rubles(low)} ₽"), None
        return (
            ParsedBudget(low, high, f"от {_format_rubles(low)} до {_format_rubles(high)} ₽"),
            None,
        )

    single_match = _SINGLE_BUDGET_RE.match(text)
    if single_match:
        amount = int(single_match.group(1).replace(" ", ""))
        if amount < MIN_BUDGET:
            return None, "Бюджет должен быть больше 0 ₽."
        if amount > MAX_BUDGET:
            return None, f"Максимальный допустимый бюджет — {_format_rubles(MAX_BUDGET)} ₽."
        if text.lower().startswith("до "):
            return ParsedBudget(MIN_BUDGET, amount, f"до {_format_rubles(amount)} ₽"), None
        return ParsedBudget(amount, amount, f"{_format_rubles(amount)} ₽"), None

    return (
        None,
        "Не удалось распознать бюджет. Введите сумму в рублях, например: "
        "<code>1500</code> или <code>от 500 до 3000</code>.",
    )


def validate_title(raw: str) -> tuple[str | None, str | None]:
    text = " ".join(raw.strip().split())
    if not text:
        return None, "Название не может быть пустым."
    if len(text) > 80:
        return None, "Название слишком длинное (максимум 80 символов)."
    return text, None


def validate_description(raw: str) -> tuple[str | None, str | None]:
    text = raw.strip()
    if len(text) > 500:
        return None, "Описание слишком длинное (максимум 500 символов)."
    return text, None


def validate_name(raw: str) -> tuple[str | None, str | None]:
    text = " ".join(raw.strip().split())
    if len(text) < 2:
        return None, "Имя должно содержать минимум 2 символа."
    if len(text) > 60:
        return None, "Имя слишком длинное (максимум 60 символов)."
    return text, None


def validate_wishlist(raw: str) -> tuple[str | None, str | None]:
    text = raw.strip()
    if len(text) > 500:
        return None, "Пожелание слишком длинное (максимум 500 символов)."
    return text, None


def parse_username(raw: str) -> tuple[str | None, str | None]:
    text = raw.strip()
    if text.startswith("https://t.me/") or text.startswith("http://t.me/"):
        text = text.rsplit("/", 1)[-1]
    elif text.startswith("t.me/"):
        text = text.rsplit("/", 1)[-1]
    match = _USERNAME_RE.match(text)
    if not match:
        return (
            None,
            "Неверный формат username. Пример: <code>@ivan_petrov</code> или <code>ivan_petrov</code> "
            "(от 4 до 32 символов: латинские буквы, цифры и _).",
        )
    return match.group(1).lower(), None


def parse_telegram_id(raw: str) -> tuple[int | None, str | None]:
    text = raw.strip()
    if not text.isdigit():
        return None, "Telegram ID должен состоять только из цифр (например: <code>123456789</code>)."
    value = int(text)
    if value <= 0 or value > 9_999_999_999_999:
        return None, "Некорректное значение Telegram ID."
    return value, None
