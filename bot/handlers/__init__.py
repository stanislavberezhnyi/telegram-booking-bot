from aiogram import Router

from bot.handlers.booking import router as booking_router


def build_root_router() -> Router:
    root = Router(name="root")
    root.include_router(booking_router)
    return root
