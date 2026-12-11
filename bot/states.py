"""FSM states for the booking conversation."""

from aiogram.fsm.state import State, StatesGroup


class BookingStates(StatesGroup):
    idle = State()
    name = State()
    phone = State()
    service = State()
    service_other = State()
    datetime_slot = State()
    confirm = State()
