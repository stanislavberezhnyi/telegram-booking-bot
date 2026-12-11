"""Append/update booking rows in Google Sheets, or mock locally."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bot.config import Settings

logger = logging.getLogger(__name__)

MOCK_FILE = Path("data/mock_bookings.jsonl")
HEADER = [
    "timestamp",
    "name",
    "phone",
    "service",
    "datetime",
    "telegram_id",
]

# phone = column C (1-based), datetime = column E
_COL_PHONE = 3
_COL_DATETIME = 5
_COL_TELEGRAM_ID = 6

_SCOPES = ("https://www.googleapis.com/auth/spreadsheets",)

# Cache gspread worksheet per spreadsheet/tab/credentials path.
_worksheet_cache: dict[str, Any] = {}


@dataclass
class BookingRow:
    telegram_user_id: int
    telegram_username: str
    name: str
    phone: str
    service: str
    datetime_text: str

    def as_sheet_row(self) -> list[str]:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        # Leading apostrophe keeps "+380…" as text under USER_ENTERED.
        phone_cell = self.phone if self.phone.startswith("'") else f"'{self.phone}"
        return [
            now,
            self.name,
            phone_cell,
            self.service,
            self.datetime_text,
            str(self.telegram_user_id),
        ]


def _cache_key(settings: Settings) -> str:
    sa = str(settings.service_account_json) if settings.service_account_json else ""
    return f"{settings.sheets_id}|{settings.worksheet}|{sa}"


def clear_worksheet_cache() -> None:
    _worksheet_cache.clear()


def _gspread_worksheet(settings: Settings):
    key = _cache_key(settings)
    cached = _worksheet_cache.get(key)
    if cached is not None:
        return cached

    import gspread
    from google.oauth2.service_account import Credentials

    assert settings.service_account_json is not None
    creds = Credentials.from_service_account_file(
        str(settings.service_account_json),
        scopes=list(_SCOPES),
    )
    client = gspread.authorize(creds)
    spreadsheet = client.open_by_key(settings.sheets_id)
    try:
        worksheet = spreadsheet.worksheet(settings.worksheet)
    except gspread.WorksheetNotFound:
        worksheet = spreadsheet.add_worksheet(
            title=settings.worksheet,
            rows=1000,
            cols=len(HEADER),
        )

    # Ensure header once without full-sheet reads on every save.
    first_row = worksheet.row_values(1)
    if not first_row:
        worksheet.append_row(HEADER, value_input_option="USER_ENTERED")

    _worksheet_cache[key] = worksheet
    return worksheet


def _append_mock(row: BookingRow) -> tuple[str, int | None]:
    MOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "saved_at_utc": datetime.now(timezone.utc).isoformat(),
        **asdict(row),
    }
    with MOCK_FILE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    logger.info("DRY_RUN / mock: booking saved to %s", MOCK_FILE)
    print(f"[mock] booking → {MOCK_FILE}")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return f"mock:{MOCK_FILE}", None


def _find_last_row_for_user(worksheet, telegram_user_id: int) -> int | None:
    values = worksheet.col_values(_COL_TELEGRAM_ID)
    target = str(telegram_user_id)
    # Skip header at index 0; sheet rows are 1-based.
    for idx in range(len(values) - 1, 0, -1):
        if values[idx].strip() == target:
            return idx + 1
    return None


def is_slot_taken(
    settings: Settings,
    datetime_text: str,
    *,
    exclude_sheet_row: int | None = None,
) -> bool:
    """True if another booking already uses this date+time slot."""
    if settings.dry_run or not settings.sheets_ready:
        return False
    worksheet = _gspread_worksheet(settings)
    slots = worksheet.col_values(_COL_DATETIME)
    needle = datetime_text.strip()
    for idx in range(1, len(slots)):  # skip header
        row_num = idx + 1
        if exclude_sheet_row is not None and row_num == exclude_sheet_row:
            continue
        if slots[idx].strip() == needle:
            return True
    return False


def _append_gspread(settings: Settings, row: BookingRow) -> tuple[str, int]:
    worksheet = _gspread_worksheet(settings)
    worksheet.append_row(row.as_sheet_row(), value_input_option="USER_ENTERED")
    # Row count from column A only (cheaper than get_all_values).
    sheet_row = len(worksheet.col_values(1))
    return f"sheets:{settings.sheets_id}/{settings.worksheet}", sheet_row


def _update_gspread(
    settings: Settings,
    row: BookingRow,
    sheet_row: int | None,
) -> tuple[str, int]:
    worksheet = _gspread_worksheet(settings)
    target_row = sheet_row
    if target_row is None or target_row < 2:
        target_row = _find_last_row_for_user(worksheet, row.telegram_user_id)
    if target_row is None:
        return _append_gspread(settings, row)
    values = row.as_sheet_row()
    worksheet.update(
        f"A{target_row}:F{target_row}",
        [values],
        value_input_option="USER_ENTERED",
    )
    return f"sheets:{settings.sheets_id}/{settings.worksheet}#row{target_row}", target_row


def save_booking(
    settings: Settings,
    row: BookingRow,
    *,
    sheet_row: int | None = None,
    update: bool = False,
) -> tuple[bool, str, int | None]:
    """
    Persist a booking.

    Returns (ok, destination_label, sheet_row_1based).
    """
    if settings.dry_run or not settings.sheets_ready:
        reason = "DRY_RUN" if settings.dry_run else "Sheets not configured"
        logger.warning("%s — writing mock row instead of Google Sheets", reason)
        dest, sr = _append_mock(row)
        return True, dest, sr

    try:
        if update:
            dest, sr = _update_gspread(settings, row, sheet_row)
        else:
            dest, sr = _append_gspread(settings, row)
        logger.info("Booking written to %s", dest)
        return True, dest, sr
    except Exception as exc:  # noqa: BLE001
        logger.exception("Google Sheets write failed")
        dest, sr = _append_mock(row)
        return False, f"sheets_error:{exc}", sr


async def is_slot_taken_async(
    settings: Settings,
    datetime_text: str,
    *,
    exclude_sheet_row: int | None = None,
) -> bool:
    return await asyncio.to_thread(
        is_slot_taken,
        settings,
        datetime_text,
        exclude_sheet_row=exclude_sheet_row,
    )


async def save_booking_async(
    settings: Settings,
    row: BookingRow,
    *,
    sheet_row: int | None = None,
    update: bool = False,
) -> tuple[bool, str, int | None]:
    return await asyncio.to_thread(
        save_booking,
        settings,
        row,
        sheet_row=sheet_row,
        update=update,
    )
