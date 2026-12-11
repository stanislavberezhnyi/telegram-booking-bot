"""Input validation for booking FSM (name, phone, service, datetime)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

# UA / PL / Latin letters, spaces, hyphen, apostrophe (’ ')
_NAME_RE = re.compile(
    r"^[A-Za-zА-Яа-яЁёІіЇїЄєҐґĄąĆćĘęŁłŃńÓóŚśŹźŻż"
    r"'\u2019\-\s]{2,60}$"
)

_SERVICE_RE = re.compile(
    r"^[A-Za-zА-Яа-яЁёІіЇїЄєҐґĄąĆćĘęŁłŃńÓóŚśŹźŻż0-9"
    r"'\"\u2019\-\s/]{2,40}$"
)

_DATE_ONLY = (
    "%d.%m.%Y",
    "%d/%m/%Y",
    "%Y-%m-%d",
)
_DATE_TIME = (
    "%d.%m.%Y %H:%M",
    "%d.%m.%Y %H.%M",
    "%d/%m/%Y %H:%M",
    "%d-%m-%Y %H:%M",
    "%Y-%m-%d %H:%M",
)

MAX_DAYS_AHEAD = 90
DEFAULT_TZ = ZoneInfo("Europe/Kyiv")


def normalize_name(raw: str) -> tuple[str | None, str | None]:
    """Return (cleaned_name, error_ua)."""
    text = " ".join((raw or "").split())
    if len(text) < 2:
        return None, "Ім'я занадто коротке (мінімум 2 літери)."
    if len(text) > 60:
        return None, "Ім'я занадто довге (максимум 60 символів)."
    if any(ch.isdigit() for ch in text):
        return None, "В імені не має бути цифр. Напишіть як у документах."
    if not _NAME_RE.fullmatch(text):
        return (
            None,
            "Використовуйте літери (укр/пол/лат), пробіл, дефіс або апостроф.",
        )
    if text.lower() in {"test", "тест", "asdf", "qwerty", "xxx"}:
        return None, "Це не схоже на справжнє ім'я. Вкажіть ім'я клієнта."
    return text, None


def normalize_phone(raw: str) -> tuple[str | None, str | None]:
    """
    Ukrainian local mobile only.

    User enters exactly 10 digits (spaces/dashes allowed, then stripped),
    typically starting with 0 (e.g. 0501112233).
    Strip that leading 0, then store +380 + remaining 9 digits
    → +380501112233 (never +3800501112233).
    """
    text = (raw or "").strip()
    digits = re.sub(r"\D", "", text)
    if len(digits) != 10:
        return None, "невірно введений номер"
    if digits.startswith("0"):
        digits = digits[1:]
    else:
        return None, "невірно введений номер"
    if len(digits) != 9:
        return None, "невірно введений номер"
    return f"+380{digits}", None


def normalize_service_other(raw: str) -> tuple[str | None, str | None]:
    """Free-text service after «Інша послуга»."""
    text = " ".join((raw or "").split())
    if len(text) < 2 or len(text) > 40:
        return None, "Напишіть назву послуги (2–40 символів)."
    if not _SERVICE_RE.fullmatch(text):
        return None, "Недопустимі символи в назві. Спробуйте ще раз."
    return text, None


def _try_parse(text: str, formats: tuple[str, ...]) -> datetime | None:
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def parse_booking_datetime(
    raw: str,
    *,
    tz: ZoneInfo | None = None,
) -> tuple[datetime | None, str | None]:
    """
    Parse user datetime text.

    Returns (aware_dt, error_ua). Real calendar dates only; today … +90 days.
    """
    zone = tz or DEFAULT_TZ
    text = " ".join((raw or "").split())
    if not text:
        return None, "Вкажіть дату і час (наприклад: 15.12.2026 14:30)."

    date_only = _try_parse(text, _DATE_ONLY)
    if date_only is not None:
        parsed = date_only.replace(hour=10, minute=0)
    else:
        parsed = _try_parse(text, _DATE_TIME)
        if parsed is None:
            return (
                None,
                "Не зрозумів дату. Формат: ДД.ММ.РРРР ГГ:ХХ "
                "(наприклад 15.12.2026 14:30). Місяць 1–12, день реальний.",
            )

    if parsed.year < 2024 or parsed.year > 2100:
        return None, "Рік виглядає неправильно. Перевірте дату."

    aware = parsed.replace(tzinfo=zone)
    now = datetime.now(zone)
    start_today = datetime.combine(now.date(), time.min, tzinfo=zone)
    latest = datetime.combine(
        now.date() + timedelta(days=MAX_DAYS_AHEAD),
        time(23, 59),
        tzinfo=zone,
    )

    if aware < start_today:
        return None, "Дата вже минула. Оберіть сьогодні або найближчі дні."

    if aware > latest:
        return (
            None,
            f"Запис лише на найближчі {MAX_DAYS_AHEAD} днів. "
            "Оберіть ближчу дату.",
        )

    if aware.date() == now.date() and aware < now - timedelta(minutes=30):
        return None, "Цей час сьогодні вже минув. Оберіть пізніший час."

    # Business hours: 08:00–21:00
    if aware.hour < 8 or aware.hour > 21 or (aware.hour == 21 and aware.minute > 0):
        return (
            None,
            "Час запису: з 08:00 до 21:00. Напишіть інший час.",
        )

    return aware, None


def format_slot(dt: datetime) -> str:
    return dt.strftime("%d.%m.%Y %H:%M")
