"""Load settings from environment. No secrets are hard-coded."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()


def _flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _load_timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception:  # noqa: BLE001 — fall back to a known IANA zone
        return ZoneInfo("Europe/Kyiv")


@dataclass(frozen=True)
class Settings:
    bot_token: str
    sheets_id: str
    service_account_json: Path | None
    worksheet: str
    dry_run: bool
    services: tuple[str, ...]
    timezone_name: str
    timezone: ZoneInfo

    @property
    def sheets_ready(self) -> bool:
        if self.dry_run:
            return False
        if not self.sheets_id:
            return False
        if self.service_account_json is None:
            return False
        return self.service_account_json.is_file()

    @property
    def telegram_ready(self) -> bool:
        return bool(self.bot_token) and not self.dry_run


def load_settings() -> Settings:
    raw_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    sa_path = Path(raw_json).expanduser() if raw_json else None

    services_raw = os.getenv(
        "SERVICES",
        "Стрижка,Фарбування,Манікюр,Консультація",
    )
    services = tuple(s.strip() for s in services_raw.split(",") if s.strip())
    if not services:
        services = ("Консультація",)

    dry_run = _flag("DRY_RUN")
    # Auto dry-run when token missing so beginners can smoke-test without secrets.
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        dry_run = True

    tz_name = os.getenv("TIMEZONE", "Europe/Kyiv").strip() or "Europe/Kyiv"

    return Settings(
        bot_token=token,
        sheets_id=os.getenv("GOOGLE_SHEETS_ID", "").strip(),
        service_account_json=sa_path,
        worksheet=os.getenv("GOOGLE_SHEETS_WORKSHEET", "Bookings").strip() or "Bookings",
        dry_run=dry_run,
        services=services,
        timezone_name=tz_name,
        timezone=_load_timezone(tz_name),
    )
