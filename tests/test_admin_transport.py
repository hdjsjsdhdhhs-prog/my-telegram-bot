"""Admin callback contracts, menus, and router composition tests."""

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from app.admin.keyboards import broadcast_confirmation, logs_menu
from app.admin.router import create_admin_router
from app.bot.callbacks import (
    BroadcastAction,
    BroadcastCallback,
    LogCallback,
    UserAction,
    UserCallback,
)
from app.core.config import Settings
from app.schemas.event import AdminLogPage
from app.states import BroadcastComposerStates


def test_admin_router_registers_commands_and_structured_callbacks() -> None:
    """The protected feature router exposes both command and callback transports."""
    router = create_admin_router(Settings(bot_token="test", admin_ids=(100,)))

    assert len(router.message.handlers) >= 10
    assert len(router.callback_query.handlers) >= 30


def test_callback_payloads_are_namespaced_and_bounded() -> None:
    """Admin navigation avoids scattered raw callback parsing and oversized payloads."""
    payloads = [
        BroadcastCallback(action=BroadcastAction.HISTORY, page=3).pack(),
        UserCallback(action=UserAction.PROFILE, user_id="a" * 36).pack(),
        LogCallback(page=4).pack(),
    ]

    assert all(len(payload.encode()) <= 64 for payload in payloads)
    assert payloads[0].startswith("bc:")
    assert payloads[1].startswith("usr:")
    assert payloads[2] == "alog:4"


def test_broadcast_confirmation_exposes_send_edit_and_cancel() -> None:
    """The only send control is grouped with explicit edit and cancellation actions."""
    keyboard = broadcast_confirmation()
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data is not None
    ]

    assert BroadcastCallback(action=BroadcastAction.SEND).pack() in callbacks
    assert BroadcastCallback(action=BroadcastAction.BACK_TO_COMPOSER).pack() in callbacks
    assert BroadcastCallback(action=BroadcastAction.CANCEL_COMPOSER).pack() in callbacks


def test_log_pagination_encodes_distinct_pages() -> None:
    """Previous and next audit buttons cannot collapse into the same raw action."""
    keyboard = logs_menu(
        AdminLogPage(items=(), page=2, has_previous=True, has_next=True)
    )
    callbacks = [
        button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data is not None
    ]

    assert LogCallback(page=1).pack() in callbacks
    assert LogCallback(page=3).pack() in callbacks


async def test_fsm_clear_discards_nonpersistent_composer_draft() -> None:
    """Cancelling a composer clears its file IDs and text from FSM storage."""
    storage = MemoryStorage()
    context = FSMContext(
        storage=storage,
        key=StorageKey(bot_id=1, chat_id=100, user_id=100),
    )
    await context.set_state(BroadcastComposerStates.composing)
    await context.update_data({"broadcast_draft": {"file_id": "telegram-file-id"}})

    await context.clear()

    assert await context.get_state() is None
    assert await context.get_data() == {}
    await storage.close()
