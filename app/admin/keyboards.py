"""Inline keyboards for protected administrator workflows."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.bot.callbacks import (
    AdminAction,
    AdminCallback,
    BroadcastAction,
    BroadcastCallback,
    BroadcastContentCallback,
    ButtonBuilderAction,
    ButtonBuilderCallback,
    LogCallback,
    SettingsAction,
    SettingsCallback,
    UserAction,
    UserCallback,
)
from app.enums import BroadcastContentType
from app.schemas.broadcast import BroadcastDraft, BroadcastPage
from app.schemas.event import AdminLogPage
from app.schemas.settings import BotSettingsData
from app.schemas.user import UserPage


def admin_menu() -> InlineKeyboardMarkup:
    """Build the complete administrator dashboard navigation."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📊 Statistics",
                    callback_data=AdminCallback(action=AdminAction.STATISTICS).pack(),
                ),
                InlineKeyboardButton(
                    text="👥 Users",
                    callback_data=AdminCallback(action=AdminAction.USERS).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📢 Broadcasts",
                    callback_data=AdminCallback(action=AdminAction.BROADCASTS).pack(),
                ),
                InlineKeyboardButton(
                    text="⚙️ Settings",
                    callback_data=AdminCallback(action=AdminAction.SETTINGS).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📋 Logs",
                    callback_data=AdminCallback(action=AdminAction.LOGS).pack(),
                )
            ],
        ]
    )


def settings_menu(settings: BotSettingsData) -> InlineKeyboardMarkup:
    """Build the runtime settings section menu."""
    notification = "🟢" if settings.new_user_notifications_enabled else "🔴"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Subscription",
                    callback_data=SettingsCallback(action=SettingsAction.SUBSCRIPTION).pack(),
                ),
                InlineKeyboardButton(
                    text="Store URL",
                    callback_data=SettingsCallback(action=SettingsAction.STORE).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="Support",
                    callback_data=SettingsCallback(action=SettingsAction.SUPPORT).pack(),
                ),
                InlineKeyboardButton(
                    text="Messages",
                    callback_data=SettingsCallback(action=SettingsAction.TEXTS).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text=f"{notification} New-user notifications",
                    callback_data=SettingsCallback(
                        action=SettingsAction.TOGGLE_NOTIFICATIONS
                    ).pack(),
                )
            ],
            [_admin_back_button()],
        ]
    )


def subscription_settings_menu(settings: BotSettingsData) -> InlineKeyboardMarkup:
    """Build subscription toggle and channel controls."""
    toggle_text = "Disable" if settings.subscription_required else "Enable"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=toggle_text,
                    callback_data=SettingsCallback(
                        action=SettingsAction.TOGGLE_SUBSCRIPTION
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text="Change Channel",
                    callback_data=SettingsCallback(action=SettingsAction.CHANGE_CHANNEL).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="Back",
                    callback_data=SettingsCallback(action=SettingsAction.MENU).pack(),
                )
            ],
        ]
    )


def text_settings_menu() -> InlineKeyboardMarkup:
    """Build editable runtime message choices."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Welcome message",
                    callback_data=SettingsCallback(action=SettingsAction.EDIT_WELCOME).pack(),
                )
            ],
            [
                InlineKeyboardButton(
                    text="Information message",
                    callback_data=SettingsCallback(
                        action=SettingsAction.EDIT_INFORMATION
                    ).pack(),
                )
            ],
            [
                InlineKeyboardButton(
                    text="Subscription message",
                    callback_data=SettingsCallback(
                        action=SettingsAction.EDIT_SUBSCRIPTION
                    ).pack(),
                )
            ],
            [
                InlineKeyboardButton(
                    text="Back",
                    callback_data=SettingsCallback(action=SettingsAction.MENU).pack(),
                )
            ],
        ]
    )


def settings_confirmation() -> InlineKeyboardMarkup:
    """Build explicit save/cancel controls for settings drafts."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Save",
                    callback_data=SettingsCallback(action=SettingsAction.CONFIRM).pack(),
                ),
                InlineKeyboardButton(
                    text="❌ Cancel",
                    callback_data=SettingsCallback(action=SettingsAction.CANCEL).pack(),
                ),
            ]
        ]
    )


def settings_cancel() -> InlineKeyboardMarkup:
    """Build a visible cancellation control for settings input steps."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Cancel",
                    callback_data=SettingsCallback(action=SettingsAction.CANCEL).pack(),
                )
            ]
        ]
    )


def users_menu() -> InlineKeyboardMarkup:
    """Build user-management navigation."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Recent users",
                    callback_data=UserCallback(action=UserAction.RECENT).pack(),
                ),
                InlineKeyboardButton(
                    text="Search",
                    callback_data=UserCallback(action=UserAction.SEARCH).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="Blocked users",
                    callback_data=UserCallback(action=UserAction.BLOCKED).pack(),
                )
            ],
            [_admin_back_button()],
        ]
    )


def user_search_cancel() -> InlineKeyboardMarkup:
    """Build a visible exit from the user-search FSM."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Cancel",
                    callback_data=UserCallback(action=UserAction.MENU).pack(),
                )
            ]
        ]
    )


def user_page_menu(
    page: UserPage,
    action: UserAction,
    *,
    search_results: bool = False,
) -> InlineKeyboardMarkup:
    """Build bounded user rows and stable pagination controls."""
    rows = [
        [
            InlineKeyboardButton(
                text=_user_label(
                    user.first_name,
                    user.username,
                    user.telegram_id,
                    is_blocked=user.is_blocked,
                ),
                callback_data=UserCallback(
                    action=UserAction.PROFILE,
                    user_id=str(user.user_id),
                ).pack(),
            )
        ]
        for user in page.items
    ]
    paging: list[InlineKeyboardButton] = []
    page_action = UserAction.SEARCH_PAGE if search_results else action
    if page.has_previous:
        paging.append(
            InlineKeyboardButton(
                text="Previous",
                callback_data=UserCallback(action=page_action, page=page.page - 1).pack(),
            )
        )
    if page.has_next:
        paging.append(
            InlineKeyboardButton(
                text="Next",
                callback_data=UserCallback(action=page_action, page=page.page + 1).pack(),
            )
        )
    if paging:
        rows.append(paging)
    rows.append(
        [
            InlineKeyboardButton(
                text="Back",
                callback_data=UserCallback(action=UserAction.MENU).pack(),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def user_profile_menu(user_id: str) -> InlineKeyboardMarkup:
    """Build safe profile actions."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Recent activity",
                    callback_data=UserCallback(
                        action=UserAction.ACTIVITY, user_id=user_id
                    ).pack(),
                )
            ],
            [
                InlineKeyboardButton(
                    text="Back to Users",
                    callback_data=UserCallback(action=UserAction.MENU).pack(),
                )
            ],
        ]
    )


def broadcast_menu() -> InlineKeyboardMarkup:
    """Build durable broadcast management navigation."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ New Broadcast",
                    callback_data=BroadcastCallback(action=BroadcastAction.NEW).pack(),
                )
            ],
            [
                InlineKeyboardButton(
                    text="📜 History",
                    callback_data=BroadcastCallback(action=BroadcastAction.HISTORY).pack(),
                ),
                InlineKeyboardButton(
                    text="📊 Statistics",
                    callback_data=BroadcastCallback(action=BroadcastAction.STATISTICS).pack(),
                ),
            ],
            [_admin_back_button()],
        ]
    )


def broadcast_content_types() -> InlineKeyboardMarkup:
    """Build supported, real Telegram content choices."""
    labels = {
        BroadcastContentType.TEXT: "Text",
        BroadcastContentType.PHOTO: "Photo",
        BroadcastContentType.VIDEO: "Video",
        BroadcastContentType.ANIMATION: "GIF / Animation",
        BroadcastContentType.DOCUMENT: "Document",
    }
    rows = [
        [
            InlineKeyboardButton(
                text=label,
                callback_data=BroadcastContentCallback(content_type=content_type.value).pack(),
            )
        ]
        for content_type, label in labels.items()
    ]
    rows.append(
        [
            InlineKeyboardButton(
                text="❌ Cancel",
                callback_data=BroadcastCallback(action=BroadcastAction.CANCEL_COMPOSER).pack(),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def composer_cancel() -> InlineKeyboardMarkup:
    """Build a visible cancellation control for composer input steps."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Cancel",
                    callback_data=BroadcastCallback(
                        action=BroadcastAction.CANCEL_COMPOSER
                    ).pack(),
                )
            ]
        ]
    )


def button_builder_cancel() -> InlineKeyboardMarkup:
    """Build a visible exit from button text and URL input steps."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Cancel",
                    callback_data=ButtonBuilderCallback(
                        action=ButtonBuilderAction.CANCEL
                    ).pack(),
                )
            ]
        ]
    )


def composer_menu(draft: BroadcastDraft) -> InlineKeyboardMarkup:
    """Build composer actions after valid content exists."""
    button_count = sum(len(row) for row in draft.buttons)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Preview",
                    callback_data=BroadcastCallback(action=BroadcastAction.PREVIEW).pack(),
                ),
                InlineKeyboardButton(
                    text="Edit text/caption",
                    callback_data=BroadcastCallback(action=BroadcastAction.EDIT_CONTENT).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="➕ Add button",
                    callback_data=BroadcastCallback(action=BroadcastAction.ADD_BUTTON).pack(),
                ),
                InlineKeyboardButton(
                    text=f"Manage buttons ({button_count})",
                    callback_data=BroadcastCallback(
                        action=BroadcastAction.MANAGE_BUTTONS
                    ).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="❌ Cancel",
                    callback_data=BroadcastCallback(action=BroadcastAction.CANCEL_COMPOSER).pack(),
                )
            ],
        ]
    )


def button_row_placement(has_buttons: bool) -> InlineKeyboardMarkup:
    """Build placement choices for a validated new URL button."""
    row: list[InlineKeyboardButton] = []
    if has_buttons:
        row.append(
            InlineKeyboardButton(
                text="Last row",
                callback_data=ButtonBuilderCallback(
                    action=ButtonBuilderAction.SAME_ROW
                ).pack(),
            )
        )
    row.append(
        InlineKeyboardButton(
            text="New row",
            callback_data=ButtonBuilderCallback(action=ButtonBuilderAction.NEW_ROW).pack(),
        )
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            row,
            [
                InlineKeyboardButton(
                    text="Cancel",
                    callback_data=ButtonBuilderCallback(
                        action=ButtonBuilderAction.CANCEL
                    ).pack(),
                )
            ],
        ]
    )


def manage_buttons_menu(draft: BroadcastDraft) -> InlineKeyboardMarkup:
    """Build selectable button list for edit/remove/reorder actions."""
    rows: list[list[InlineKeyboardButton]] = []
    index = 0
    for row_number, row in enumerate(draft.buttons, start=1):
        for button in row:
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"{row_number}. {button.text}",
                        callback_data=ButtonBuilderCallback(
                            action=ButtonBuilderAction.SELECT, index=index
                        ).pack(),
                    )
                ]
            )
            index += 1
    rows.append(
        [
            InlineKeyboardButton(
                text="✅ Done",
                callback_data=ButtonBuilderCallback(action=ButtonBuilderAction.DONE).pack(),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def selected_button_menu(index: int) -> InlineKeyboardMarkup:
    """Build edit/remove/reorder controls for one selected button."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Edit",
                    callback_data=ButtonBuilderCallback(
                        action=ButtonBuilderAction.EDIT, index=index
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text="Remove",
                    callback_data=ButtonBuilderCallback(
                        action=ButtonBuilderAction.REMOVE, index=index
                    ).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="Move up",
                    callback_data=ButtonBuilderCallback(
                        action=ButtonBuilderAction.MOVE_UP, index=index
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text="Move down",
                    callback_data=ButtonBuilderCallback(
                        action=ButtonBuilderAction.MOVE_DOWN, index=index
                    ).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="Back",
                    callback_data=BroadcastCallback(
                        action=BroadcastAction.MANAGE_BUTTONS
                    ).pack(),
                )
            ],
        ]
    )


def broadcast_confirmation() -> InlineKeyboardMarkup:
    """Require explicit send confirmation after preview."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Send",
                    callback_data=BroadcastCallback(action=BroadcastAction.SEND).pack(),
                ),
                InlineKeyboardButton(
                    text="✏️ Edit",
                    callback_data=BroadcastCallback(
                        action=BroadcastAction.BACK_TO_COMPOSER
                    ).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="❌ Cancel",
                    callback_data=BroadcastCallback(action=BroadcastAction.CANCEL_COMPOSER).pack(),
                )
            ],
        ]
    )


def broadcast_history_menu(page: BroadcastPage) -> InlineKeyboardMarkup:
    """Build newest-first broadcast history with bounded pagination."""
    rows = [
        [
            InlineKeyboardButton(
                text=(
                    f"{item.created_at:%d.%m %H:%M} · {item.content_type.value} · "
                    f"{item.status.value}"
                ),
                callback_data=BroadcastCallback(
                    action=BroadcastAction.DETAILS,
                    broadcast_id=str(item.broadcast_id),
                ).pack(),
            )
        ]
        for item in page.items
    ]
    paging: list[InlineKeyboardButton] = []
    if page.has_previous:
        paging.append(
            InlineKeyboardButton(
                text="Previous",
                callback_data=BroadcastCallback(
                    action=BroadcastAction.HISTORY, page=page.page - 1
                ).pack(),
            )
        )
    if page.has_next:
        paging.append(
            InlineKeyboardButton(
                text="Next",
                callback_data=BroadcastCallback(
                    action=BroadcastAction.HISTORY, page=page.page + 1
                ).pack(),
            )
        )
    if paging:
        rows.append(paging)
    rows.append(
        [
            InlineKeyboardButton(
                text="Back",
                callback_data=BroadcastCallback(action=BroadcastAction.MENU).pack(),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def broadcast_details_menu(broadcast_id: str, *, cancellable: bool) -> InlineKeyboardMarkup:
    """Build detail actions for one durable broadcast."""
    rows = [
        [
            InlineKeyboardButton(
                text="Refresh progress",
                callback_data=BroadcastCallback(
                    action=BroadcastAction.PROGRESS, broadcast_id=broadcast_id
                ).pack(),
            )
        ]
    ]
    if cancellable:
        rows.append(
            [
                InlineKeyboardButton(
                    text="Cancel broadcast",
                    callback_data=BroadcastCallback(
                        action=BroadcastAction.CANCEL_JOB, broadcast_id=broadcast_id
                    ).pack(),
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="Back to History",
                callback_data=BroadcastCallback(action=BroadcastAction.HISTORY).pack(),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def logs_menu(page: AdminLogPage) -> InlineKeyboardMarkup:
    """Build bounded audit-log pagination."""
    row: list[InlineKeyboardButton] = []
    if page.has_previous:
        row.append(
            InlineKeyboardButton(
                text="Previous",
                callback_data=LogCallback(page=page.page - 1).pack(),
            )
        )
    if page.has_next:
        row.append(
            InlineKeyboardButton(
                text="Next",
                callback_data=LogCallback(page=page.page + 1).pack(),
            )
        )
    rows = [row] if row else []
    rows.append([_admin_back_button()])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _admin_back_button() -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text="Back",
        callback_data=AdminCallback(action=AdminAction.BACK).pack(),
    )


def _user_label(
    first_name: str | None,
    username: str | None,
    telegram_id: int,
    *,
    is_blocked: bool,
) -> str:
    identity = f"@{username}" if username else first_name or str(telegram_id)
    prefix = "Blocked: " if is_blocked else ""
    return f"{prefix}{identity}"[:64]
