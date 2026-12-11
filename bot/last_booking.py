"""Remember the last booking per Telegram user (for edit / menu)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

STORE_PATH = Path("data/last_bookings.json")


def _load() -> dict[str, Any]:
    if not STORE_PATH.is_file():
        return {}
    try:
        return json.loads(STORE_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        logger.exception("Failed to read last bookings store")
        return {}


def _save(data: dict[str, Any]) -> None:
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STORE_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def get_last(telegram_user_id: int) -> dict[str, Any] | None:
    raw = _load().get(str(telegram_user_id))
    return raw if isinstance(raw, dict) else None


def set_last(telegram_user_id: int, booking: dict[str, Any]) -> None:
    data = _load()
    data[str(telegram_user_id)] = booking
    _save(data)
