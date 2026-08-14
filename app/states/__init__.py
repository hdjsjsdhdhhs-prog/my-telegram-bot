"""Separate finite-state groups for administrator workflows."""

from aiogram.fsm.state import State, StatesGroup


class SettingsEditStates(StatesGroup):
    """Runtime settings input and confirmation states."""

    awaiting_channel_id = State()
    awaiting_channel_url = State()
    awaiting_value = State()
    awaiting_confirmation = State()


class UserSearchStates(StatesGroup):
    """User search query and paginated result states."""

    awaiting_query = State()
    browsing_results = State()


class BroadcastComposerStates(StatesGroup):
    """Broadcast content, editing, preview, and confirmation states."""

    awaiting_content = State()
    composing = State()
    awaiting_content_edit = State()
    awaiting_confirmation = State()


class ButtonBuilderStates(StatesGroup):
    """Broadcast URL-button creation and editing states."""

    awaiting_text = State()
    awaiting_url = State()
    choosing_row = State()
    managing = State()
    awaiting_edit_text = State()
    awaiting_edit_url = State()


__all__ = [
    "BroadcastComposerStates",
    "ButtonBuilderStates",
    "SettingsEditStates",
    "UserSearchStates",
]
