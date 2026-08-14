"""Namespaced, validated callback payload contracts."""

from enum import StrEnum

from aiogram.filters.callback_data import CallbackData


class MenuAction(StrEnum):
    """Public main-menu callback actions."""

    INFORMATION = "information"


class SubscriptionAction(StrEnum):
    """Mandatory-subscription callback actions."""

    CHECK = "check"


class AdminAction(StrEnum):
    """Administrator menu actions."""

    STATISTICS = "statistics"
    BROADCASTS = "broadcasts"
    USERS = "users"
    SETTINGS = "settings"
    LOGS = "logs"
    TOGGLE_SUBSCRIPTION = "toggle_subscription"
    TOGGLE_NEW_USER_NOTIFICATIONS = "toggle_new_user_notifications"
    BACK = "back"


class MenuCallback(CallbackData, prefix="menu"):
    """Payload for public main-menu commands."""

    action: MenuAction


class SubscriptionCallback(CallbackData, prefix="subscription"):
    """Payload for subscription-gate commands."""

    action: SubscriptionAction


class AdminCallback(CallbackData, prefix="admin"):
    """Payload for protected administrator commands."""

    action: AdminAction


class LogCallback(CallbackData, prefix="alog"):
    """Payload for bounded administrator log pagination."""

    page: int = 0


class SettingsAction(StrEnum):
    """Persistent settings panel actions."""

    MENU = "menu"
    SUBSCRIPTION = "subscription"
    TOGGLE_SUBSCRIPTION = "toggle_subscription"
    CHANGE_CHANNEL = "change_channel"
    STORE = "store"
    SUPPORT = "support"
    TEXTS = "texts"
    EDIT_WELCOME = "edit_welcome"
    EDIT_INFORMATION = "edit_information"
    EDIT_SUBSCRIPTION = "edit_subscription"
    TOGGLE_NOTIFICATIONS = "toggle_notifications"
    CONFIRM = "confirm"
    CANCEL = "cancel"


class SettingsCallback(CallbackData, prefix="aset"):
    """Payload for protected settings workflows."""

    action: SettingsAction


class UserAction(StrEnum):
    """Administrator user-management actions."""

    MENU = "menu"
    RECENT = "recent"
    BLOCKED = "blocked"
    SEARCH = "search"
    SEARCH_PAGE = "search_page"
    PROFILE = "profile"
    ACTIVITY = "activity"


class UserCallback(CallbackData, prefix="usr"):
    """Payload for bounded user lists and profiles."""

    action: UserAction
    page: int = 0
    user_id: str = ""


class BroadcastAction(StrEnum):
    """Administrator broadcast menu and composer actions."""

    MENU = "menu"
    NEW = "new"
    HISTORY = "history"
    STATISTICS = "statistics"
    DETAILS = "details"
    PROGRESS = "progress"
    CANCEL_JOB = "cancel_job"
    PREVIEW = "preview"
    SEND = "send"
    EDIT_CONTENT = "edit_content"
    ADD_BUTTON = "add_button"
    MANAGE_BUTTONS = "manage_buttons"
    CANCEL_COMPOSER = "cancel_composer"
    BACK_TO_COMPOSER = "back_to_composer"


class BroadcastCallback(CallbackData, prefix="bc"):
    """Payload for broadcast menus, history, and confirmation."""

    action: BroadcastAction
    page: int = 0
    broadcast_id: str = ""


class BroadcastContentCallback(CallbackData, prefix="bct"):
    """Payload for selecting supported Telegram content types."""

    content_type: str


class ButtonBuilderAction(StrEnum):
    """URL-button builder actions."""

    SELECT = "select"
    SAME_ROW = "same_row"
    NEW_ROW = "new_row"
    EDIT = "edit"
    REMOVE = "remove"
    MOVE_UP = "move_up"
    MOVE_DOWN = "move_down"
    DONE = "done"
    CANCEL = "cancel"


class ButtonBuilderCallback(CallbackData, prefix="bbtn"):
    """Payload for button placement and management."""

    action: ButtonBuilderAction
    index: int = -1
