"""Entry point: run Telegram booking bot (or dry-run demo without token)."""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from bot.config import Settings, load_settings
from bot.handlers import build_root_router
from bot.sheets import BookingRow, save_booking

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("bot")


async def run_bot(settings: Settings) -> None:
    bot = Bot(token=settings.bot_token)
    dp = Dispatcher(storage=MemoryStorage())
    dp["settings"] = settings
    dp.include_router(build_root_router())

    @dp.update.outer_middleware()
    async def inject_settings(handler, event, data):  # type: ignore[no-untyped-def]
        data["settings"] = settings
        return await handler(event, data)

    mode = "Sheets" if settings.sheets_ready else "mock/local file"
    logger.info(
        "Starting polling (%s backend, tz=%s)",
        mode,
        settings.timezone_name,
    )
    await dp.start_polling(bot)


def run_dry_demo(settings: Settings) -> None:
    """No BOT_TOKEN: simulate one booking append to verify the pipeline."""
    print("=== DRY_RUN demo (no Telegram polling) ===")
    print("Set BOT_TOKEN in .env to talk to a real bot.")
    if not settings.sheets_ready:
        print(
            "Google Sheets not configured — "
            "writing to data/mock_bookings.jsonl"
        )
    row = BookingRow(
        telegram_user_id=0,
        telegram_username="dry_run",
        name="Тест Клієнт",
        phone="+380501112233",
        service=settings.services[0],
        datetime_text="15.12.2026 14:30",
    )
    ok, dest, sheet_row = save_booking(settings, row)
    print(f"ok={ok} destination={dest} sheet_row={sheet_row}")
    print("Done.")


def main() -> None:
    settings = load_settings()
    if not settings.telegram_ready:
        run_dry_demo(settings)
        return
    try:
        asyncio.run(run_bot(settings))
    except KeyboardInterrupt:
        logger.info("Stopped by user")
        sys.exit(0)


if __name__ == "__main__":
    main()
