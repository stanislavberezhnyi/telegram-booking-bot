"""Booking conversation: name → phone → service → datetime → confirm."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import default_state
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from bot.config import Settings
from bot.last_booking import get_last, set_last
from bot.sheets import BookingRow, is_slot_taken_async, save_booking_async
from bot.states import BookingStates
from bot.validation import (
    format_slot,
    normalize_name,
    normalize_phone,
    normalize_service_other,
    parse_booking_datetime,
)

router = Router(name="booking")

BACK_CB = "nav:back"
OTHER_SVC_CB = "svc:other"
MENU_AGAIN_CB = "menu:again"
MENU_EDIT_CB = "menu:edit"

BTN_AGAIN = "Новий запис"
BTN_EDIT = "Редагувати запис"


def _back_row() -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(text="⬅️ Назад", callback_data=BACK_CB)]


def _menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=BTN_AGAIN, callback_data=MENU_AGAIN_CB)],
            [InlineKeyboardButton(text=BTN_EDIT, callback_data=MENU_EDIT_CB)],
        ]
    )


def _services_keyboard(services: tuple[str, ...]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=name, callback_data=f"svc:{idx}")]
        for idx, name in enumerate(services)
    ]
    rows.append(
        [InlineKeyboardButton(text="Інша послуга", callback_data=OTHER_SVC_CB)]
    )
    rows.append(_back_row())
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _back_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[_back_row()])


def _confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Підтвердити", callback_data="confirm:yes"),
                InlineKeyboardButton(text="❌ Скасувати", callback_data="confirm:no"),
            ],
            _back_row(),
        ]
    )


def _summary(data: dict) -> str:
    title = "Перевірте зміни:" if data.get("editing") else "Перевірте запис:"
    return (
        f"{title}\n\n"
        f"• Ім'я: {data.get('name')}\n"
        f"• Телефон: {data.get('phone')}\n"
        f"• Послуга: {data.get('service')}\n"
        f"• Дата/час: {data.get('datetime')}\n\n"
        "Підтвердити або Назад."
    )


def prompt_name(current: str | None = None) -> str:
    extra = f"\nЗараз: {current}" if current else ""
    return (
        "Крок 1/5 — ім'я\n\n"
        "Як до вас звертатись?\n"
        f"Приклад: Марія, Anna Nowak{extra}"
    )


def prompt_phone(current: str | None = None) -> tuple[str, InlineKeyboardMarkup]:
    extra = f"\nЗараз: {current}" if current else ""
    text = f"Крок 2/5 — телефон\n\nВпишіть свій номер{extra}"
    return text, _back_keyboard()


def prompt_service(settings: Settings) -> tuple[str, InlineKeyboardMarkup]:
    text = "Крок 3/5 — послуга\n\nОберіть кнопку нижче:"
    return text, _services_keyboard(settings.services)


def prompt_service_other() -> tuple[str, InlineKeyboardMarkup]:
    text = (
        "Крок 3/5 — інша послуга\n\n"
        "Напишіть назву послуги (2–40 символів)."
    )
    return text, _back_keyboard()


def prompt_datetime(current: str | None = None) -> tuple[str, InlineKeyboardMarkup]:
    extra = f"\nЗараз: {current}" if current else ""
    text = (
        "Крок 4/5 — дата і час\n\n"
        "Формат: ДД.ММ.РРРР ГГ:ХХ\n"
        f"Приклад: 15.12.2026 14:30{extra}\n"
        "(сьогодні…+90 днів, 08:00–21:00)"
    )
    return text, _back_keyboard()


async def _ask_name(target: Message, state: FSMContext | None = None) -> None:
    current = None
    if state is not None:
        data = await state.get_data()
        current = data.get("name") if data.get("editing") else None
    await target.answer(prompt_name(current))


async def _ask_phone(target: Message, state: FSMContext | None = None) -> None:
    current = None
    if state is not None:
        data = await state.get_data()
        current = data.get("phone") if data.get("editing") else None
    text, kb = prompt_phone(current)
    await target.answer(text, reply_markup=kb)


async def _ask_service(target: Message, settings: Settings) -> None:
    text, kb = prompt_service(settings)
    await target.answer(text, reply_markup=kb)


async def _ask_service_other(target: Message) -> None:
    text, kb = prompt_service_other()
    await target.answer(text, reply_markup=kb)


async def _ask_datetime(target: Message, state: FSMContext | None = None) -> None:
    current = None
    if state is not None:
        data = await state.get_data()
        current = data.get("datetime") if data.get("editing") else None
    text, kb = prompt_datetime(current)
    await target.answer(text, reply_markup=kb)


def _format_last_booking(last: dict) -> str:
    return (
        "Ваш запис:\n"
        f"• Ім'я: {last.get('name', '—')}\n"
        f"• Телефон: {last.get('phone', '—')}\n"
        f"• Послуга: {last.get('service', '—')}\n"
        f"• Дата/час: {last.get('datetime', '—')}"
    )


async def _show_menu(
    target: Message,
    *,
    user_id: int,
    after_success: bool = False,
) -> None:
    last = get_last(user_id)
    parts: list[str] = []
    if after_success:
        parts.append("Що далі?")
    if last:
        parts.append(_format_last_booking(last))
    parts.append("Оберіть дію:")
    await target.answer("\n\n".join(parts), reply_markup=_menu_keyboard())


async def _begin_new_booking(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(BookingStates.name)
    await state.update_data(editing=False, sheet_row=None)
    await _ask_name(message, state)


async def _begin_edit_booking(
    message: Message,
    state: FSMContext,
    user_id: int,
) -> None:
    last = get_last(user_id)
    if not last:
        await message.answer("Поки немає запису для редагування.")
        await _begin_new_booking(message, state)
        return
    await state.clear()
    await state.set_state(BookingStates.name)
    await state.update_data(
        editing=True,
        sheet_row=last.get("sheet_row"),
        name=last.get("name"),
        phone=last.get("phone"),
        service=last.get("service"),
        datetime=last.get("datetime"),
    )
    await message.answer("Редагуємо останній запис. Пройдіть кроки знову.")
    await _ask_name(message, state)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    user = message.from_user
    uid = user.id if user else 0
    if get_last(uid):
        await state.set_state(BookingStates.idle)
        await _show_menu(message, user_id=uid)
        return
    await _begin_new_booking(message, state)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    user = message.from_user
    uid = user.id if user else 0
    await state.set_state(BookingStates.idle)
    if get_last(uid):
        await message.answer("Скасовано.")
        await _show_menu(message, user_id=uid)
    else:
        await message.answer("Скасовано. /start — новий запис.")


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "Команди:\n"
        "/start — меню або новий запис\n"
        "/cancel — скасувати\n"
        "/help — підказка\n\n"
        f"Кнопки: «{BTN_AGAIN}», «{BTN_EDIT}»."
    )


@router.callback_query(F.data == MENU_AGAIN_CB)
async def menu_again(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await _begin_new_booking(callback.message, state)
    await callback.answer()


@router.callback_query(F.data == MENU_EDIT_CB)
async def menu_edit(callback: CallbackQuery, state: FSMContext) -> None:
    user = callback.from_user
    uid = user.id if user else 0
    if callback.message:
        await _begin_edit_booking(callback.message, state, uid)
    await callback.answer()


@router.message(StateFilter(BookingStates.idle))
@router.message(StateFilter(default_state))
async def idle_or_default_message(message: Message, state: FSMContext) -> None:
    """Any idle message → short menu (if we already have a booking)."""
    # Avoid stealing command messages (handled above) and active booking states.
    current = await state.get_state()
    if current not in {None, BookingStates.idle.state}:
        return
    user = message.from_user
    uid = user.id if user else 0
    if get_last(uid):
        await state.set_state(BookingStates.idle)
        await _show_menu(message, user_id=uid)
    else:
        await _begin_new_booking(message, state)


@router.callback_query(F.data == BACK_CB)
async def nav_back(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
) -> None:
    current = await state.get_state()
    msg = callback.message
    if msg is None:
        await callback.answer()
        return

    if current == BookingStates.phone.state:
        await state.set_state(BookingStates.name)
        await _ask_name(msg, state)
    elif current == BookingStates.service.state:
        await state.set_state(BookingStates.phone)
        await _ask_phone(msg, state)
    elif current == BookingStates.service_other.state:
        await state.set_state(BookingStates.service)
        await _ask_service(msg, settings)
    elif current == BookingStates.datetime_slot.state:
        await state.set_state(BookingStates.service)
        await _ask_service(msg, settings)
    elif current == BookingStates.confirm.state:
        await state.set_state(BookingStates.datetime_slot)
        await _ask_datetime(msg, state)
    else:
        await callback.answer("Немає попереднього кроку", show_alert=True)
        return

    await callback.answer()


@router.message(BookingStates.name)
async def process_name(message: Message, state: FSMContext) -> None:
    name, err = normalize_name(message.text or "")
    if err or name is None:
        data = await state.get_data()
        cur = data.get("name") if data.get("editing") else None
        await message.answer(f"❌ {err}\n\n{prompt_name(cur)}")
        return
    await state.update_data(name=name)
    await state.set_state(BookingStates.phone)
    await _ask_phone(message, state)


@router.message(BookingStates.phone)
async def process_phone(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    phone, err = normalize_phone(message.text or "")
    if err or phone is None:
        await message.answer(
            err or "невірно введений номер",
            reply_markup=_back_keyboard(),
        )
        return
    await state.update_data(phone=phone)
    await state.set_state(BookingStates.service)
    await _ask_service(message, settings)


@router.callback_query(BookingStates.service, F.data == OTHER_SVC_CB)
async def process_service_other_btn(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    await state.set_state(BookingStates.service_other)
    if callback.message:
        await _ask_service_other(callback.message)
    await callback.answer()


@router.callback_query(BookingStates.service, F.data.startswith("svc:"))
async def process_service_callback(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
) -> None:
    assert callback.data is not None
    if callback.data == OTHER_SVC_CB:
        return
    idx_raw = callback.data.split(":", 1)[1]
    try:
        idx = int(idx_raw)
        service = settings.services[idx]
    except (ValueError, IndexError):
        await callback.answer("Невідома послуга", show_alert=True)
        return

    await state.update_data(service=service)
    await state.set_state(BookingStates.datetime_slot)
    if callback.message:
        await _ask_datetime(callback.message, state)
    await callback.answer()


@router.message(BookingStates.service)
async def process_service_text_blocked(message: Message, settings: Settings) -> None:
    text, kb = prompt_service(settings)
    await message.answer(
        "❌ Оберіть послугу кнопкою (або «Інша послуга»).\n\n" + text,
        reply_markup=kb,
    )


@router.message(BookingStates.service_other)
async def process_service_other_text(message: Message, state: FSMContext) -> None:
    service, err = normalize_service_other(message.text or "")
    if err or service is None:
        text, kb = prompt_service_other()
        await message.answer(f"❌ {err}\n\n{text}", reply_markup=kb)
        return
    await state.update_data(service=service)
    await state.set_state(BookingStates.datetime_slot)
    await _ask_datetime(message, state)


@router.message(BookingStates.datetime_slot)
async def process_datetime(
    message: Message,
    state: FSMContext,
    settings: Settings,
) -> None:
    parsed, err = parse_booking_datetime(
        message.text or "",
        tz=settings.timezone,
    )
    if err or parsed is None:
        data = await state.get_data()
        cur = data.get("datetime") if data.get("editing") else None
        text, kb = prompt_datetime(cur)
        await message.answer(f"❌ {err}\n\n{text}", reply_markup=kb)
        return
    await state.update_data(datetime=format_slot(parsed))
    await state.set_state(BookingStates.confirm)
    data = await state.get_data()
    await message.answer(_summary(data), reply_markup=_confirm_keyboard())


@router.callback_query(BookingStates.confirm, F.data == "confirm:yes")
async def confirm_yes(
    callback: CallbackQuery,
    state: FSMContext,
    settings: Settings,
) -> None:
    data = await state.get_data()
    user = callback.from_user
    uid = user.id if user else 0
    row = BookingRow(
        telegram_user_id=uid,
        telegram_username=(user.username or "") if user else "",
        name=str(data.get("name", "")),
        phone=str(data.get("phone", "")),
        service=str(data.get("service", "")),
        datetime_text=str(data.get("datetime", "")),
    )
    editing = bool(data.get("editing"))
    sheet_row = data.get("sheet_row")
    sheet_row_int = int(sheet_row) if sheet_row else None

    # Double-booking guard: same date+time already taken (own edit row excluded).
    taken = await is_slot_taken_async(
        settings,
        row.datetime_text,
        exclude_sheet_row=sheet_row_int if editing else None,
    )
    if taken:
        await state.set_state(BookingStates.datetime_slot)
        if callback.message:
            text, kb = prompt_datetime(row.datetime_text)
            await callback.message.answer(
                "❌ Цей час уже зайнятий. Оберіть інший час.\n\n" + text,
                reply_markup=kb,
            )
        await callback.answer()
        return

    ok, dest, new_row = await save_booking_async(
        settings,
        row,
        sheet_row=sheet_row_int,
        update=editing,
    )

    await state.set_state(BookingStates.idle)

    if ok:
        set_last(
            uid,
            {
                "name": row.name,
                "phone": row.phone,
                "service": row.service,
                "datetime": row.datetime_text,
                "sheet_row": new_row,
                "dest": dest,
            },
        )
        if dest.startswith("sheets:"):
            text = "✅ Запис оновлено." if editing else "✅ Запис збережено."
        else:
            text = "✅ Запис прийнято."
    else:
        text = "⚠️ Помилка збереження. Спробуйте ще раз."

    if callback.message:
        await callback.message.answer(text)
        await _show_menu(callback.message, user_id=uid, after_success=True)
    await callback.answer()

@router.callback_query(BookingStates.confirm, F.data == "confirm:no")
async def confirm_no(callback: CallbackQuery, state: FSMContext) -> None:
    user = callback.from_user
    uid = user.id if user else 0
    await state.set_state(BookingStates.idle)
    if callback.message:
        if get_last(uid):
            await callback.message.answer("Скасовано.")
            await _show_menu(callback.message, user_id=uid)
        else:
            await callback.message.answer("Скасовано. /start — новий запис.")
    await callback.answer()
