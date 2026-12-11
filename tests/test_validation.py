"""Unit tests for booking input validation."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from bot.validation import (
    format_slot,
    normalize_name,
    normalize_phone,
    parse_booking_datetime,
)

TZ = ZoneInfo("Europe/Kyiv")


def test_normalize_phone_strips_leading_zero() -> None:
    phone, err = normalize_phone("0501112233")
    assert err is None
    assert phone == "+380501112233"


def test_normalize_phone_allows_spaces() -> None:
    phone, err = normalize_phone("050 111 22 33")
    assert err is None
    assert phone == "+380501112233"


def test_normalize_phone_rejects_wrong_length() -> None:
    phone, err = normalize_phone("501112233")
    assert phone is None
    assert err == "невірно введений номер"


def test_normalize_phone_rejects_without_leading_zero() -> None:
    phone, err = normalize_phone("5011122330")
    assert phone is None
    assert err == "невірно введений номер"


def test_normalize_name_ok() -> None:
    name, err = normalize_name("Марія")
    assert err is None
    assert name == "Марія"


def test_normalize_name_rejects_digits() -> None:
    name, err = normalize_name("User123")
    assert name is None
    assert err is not None


def test_normalize_name_rejects_too_short() -> None:
    name, err = normalize_name("A")
    assert name is None
    assert "коротке" in (err or "")


def test_parse_booking_datetime_valid_future() -> None:
    when = datetime.now(TZ) + timedelta(days=2)
    when = when.replace(hour=14, minute=30, second=0, microsecond=0)
    text = format_slot(when)
    parsed, err = parse_booking_datetime(text, tz=TZ)
    assert err is None
    assert parsed is not None
    assert parsed.hour == 14
    assert parsed.minute == 30


def test_parse_booking_datetime_rejects_nonsense() -> None:
    parsed, err = parse_booking_datetime("45.23.213123", tz=TZ)
    assert parsed is None
    assert err is not None


def test_parse_booking_datetime_rejects_past_day() -> None:
    past = datetime.now(TZ) - timedelta(days=3)
    text = past.strftime("%d.%m.%Y 12:00")
    parsed, err = parse_booking_datetime(text, tz=TZ)
    assert parsed is None
    assert err is not None
