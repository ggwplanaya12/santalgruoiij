from aiogram.fsm.state import State, StatesGroup


class CreateGameStates(StatesGroup):
    waiting_for_title = State()
    waiting_for_budget = State()
    waiting_for_date = State()
    waiting_for_description = State()


class JoinGameStates(StatesGroup):
    waiting_for_name = State()
    waiting_for_wishlist = State()


class ManualInviteStates(StatesGroup):
    waiting_for_username = State()
    waiting_for_telegram_id = State()


class EditGameStates(StatesGroup):
    waiting_for_budget = State()
    waiting_for_date = State()
    waiting_for_title = State()
    waiting_for_description = State()


class ProfileStates(StatesGroup):
    waiting_for_name = State()
    waiting_for_wishlist = State()
