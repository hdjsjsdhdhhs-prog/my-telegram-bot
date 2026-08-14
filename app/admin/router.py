"""Protected administrator panel and finite-state workflows."""

from datetime import datetime
from html import escape
from uuid import UUID

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from pydantic import ValidationError

from app.admin.keyboards import (
    admin_menu,
    broadcast_confirmation,
    broadcast_content_types,
    broadcast_details_menu,
    broadcast_history_menu,
    broadcast_menu,
    button_builder_cancel,
    button_row_placement,
    composer_cancel,
    composer_menu,
    logs_menu,
    manage_buttons_menu,
    selected_button_menu,
    settings_cancel,
    settings_confirmation,
    settings_menu,
    subscription_settings_menu,
    text_settings_menu,
    user_page_menu,
    user_profile_menu,
    user_search_cancel,
    users_menu,
)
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
from app.bot.filters.admin import AdminFilter
from app.core.config import Settings
from app.core.exceptions import BroadcastError, ConfigurationError
from app.enums import BroadcastContentType, EventType
from app.models.broadcast import BroadcastStatus
from app.schemas.analytics import BroadcastStatistics, UserStatistics
from app.schemas.broadcast import (
    BroadcastDetails,
    BroadcastDraft,
    BroadcastPage,
    BroadcastProgress,
)
from app.schemas.event import AdminLogPage
from app.schemas.settings import BotSettingsData
from app.schemas.user import UserActivityItem, UserPage, UserProfile
from app.services.analytics_service import AnalyticsService
from app.services.broadcast_composer_service import BroadcastComposerService
from app.services.broadcast_service import BroadcastService
from app.services.event_service import EventService
from app.services.settings_service import BotSettingsService
from app.services.user_service import UserService
from app.states import (
    BroadcastComposerStates,
    ButtonBuilderStates,
    SettingsEditStates,
    UserSearchStates,
)

_DRAFT_KEY = "broadcast_draft"
_SEARCH_QUERY_KEY = "user_search_query"
_SETTING_KIND_KEY = "setting_kind"
_SETTING_VALUE_KEY = "setting_value"
_CHANNEL_ID_KEY = "channel_id"
_BUTTON_TEXT_KEY = "button_text"
_BUTTON_INDEX_KEY = "button_index"


def _format_datetime(value: datetime | None) -> str:
    return value.strftime("%d.%m.%Y %H:%M") if value is not None else "Not available"


def _dashboard_text(total: int, active: int, blocked: int) -> str:
    return (
        "Admin Panel\n\n"
        f"Users: {total}\n"
        f"Active: {active}\n"
        f"Blocked: {blocked}"
    )


def _user_statistics_text(statistics: UserStatistics) -> str:
    return (
        "User statistics\n\n"
        f"Total users: {statistics.total_users}\n"
        f"New today: {statistics.new_today}\n"
        f"New yesterday: {statistics.new_yesterday}\n"
        f"New this week: {statistics.new_this_week}\n"
        f"New this month: {statistics.new_this_month}\n"
        f"Active today: {statistics.active_today}\n"
        f"Active this week: {statistics.active_this_week}\n"
        f"Total starts: {statistics.total_starts}\n"
        f"Average starts: {statistics.average_starts:.1f}\n"
        f"Subscribed: {statistics.subscribed_users}\n"
        f"Blocked: {statistics.blocked_users}"
    )


def _broadcast_statistics_text(statistics: BroadcastStatistics) -> str:
    return (
        "Broadcast statistics\n\n"
        f"Total: {statistics.total_broadcasts}\n"
        f"Completed: {statistics.completed}\n"
        f"Running: {statistics.running}\n"
        f"Failed: {statistics.failed}\n"
        f"Cancelled: {statistics.cancelled}\n"
        f"Messages attempted: {statistics.attempted_messages}\n"
        f"Delivered: {statistics.successful_deliveries}\n"
        f"Delivery failures: {statistics.failed_deliveries}\n"
        f"Blocked users: {statistics.blocked_users}\n"
        f"Average success rate: {statistics.average_success_rate:.1f}%"
    )


def _settings_text(settings: BotSettingsData) -> str:
    subscription = "Enabled" if settings.subscription_required else "Disabled"
    notifications = "Enabled" if settings.new_user_notifications_enabled else "Disabled"
    return (
        "Runtime settings\n\n"
        f"Mandatory subscription: {subscription}\n"
        f"Store URL: {settings.store_url}\n"
        f"Support URL: {settings.support_url or 'Not set'}\n"
        f"New-user notifications: {notifications}"
    )


def _subscription_settings_text(settings: BotSettingsData) -> str:
    status = "Enabled" if settings.subscription_required else "Disabled"
    return (
        "Subscription\n\n"
        f"Status: {status}\n"
        f"Channel ID: {settings.subscription_channel_id or 'Not set'}\n"
        f"Channel URL: {settings.subscription_channel_url or 'Not set'}"
    )


def _user_page_text(page: UserPage, title: str) -> str:
    return f"{title}\n\nPage {page.page + 1}\nResults: {len(page.items)}"


def _user_profile_text(profile: UserProfile) -> str:
    name = " ".join(
        escape(part) for part in (profile.first_name, profile.last_name) if part
    ) or "Not provided"
    username = f"@{escape(profile.username)}" if profile.username else "Not provided"
    return (
        "User\n\n"
        f"Name: {name}\n"
        f"Username: {username}\n"
        f"Telegram ID: {profile.telegram_id}\n\n"
        f"Registered: {_format_datetime(profile.registered_at)}\n"
        f"Last activity: {_format_datetime(profile.last_activity_at)}\n"
        f"Last start: {_format_datetime(profile.last_start_at)}\n"
        f"Starts: {profile.start_count}\n"
        f"Subscription: {profile.subscription_status.value}\n"
        f"Subscription checked: {_format_datetime(profile.subscription_checked_at)}\n"
        f"Active: {'Yes' if profile.is_active else 'No'}\n"
        f"Blocked: {'Yes' if profile.is_blocked else 'No'}"
    )


def _activity_text(activity: tuple[UserActivityItem, ...]) -> str:
    if not activity:
        return "Recent activity\n\nNo recorded events."
    rows = [
        f"{_format_datetime(item.created_at)} - {item.event_type.value}"
        for item in activity
    ]
    return "Recent activity\n\n" + "\n".join(rows)


def _broadcast_history_text(page: BroadcastPage) -> str:
    return f"Broadcast history\n\nPage {page.page + 1}\nResults: {len(page.items)}"


def _broadcast_details_text(details: BroadcastDetails) -> str:
    button_count = sum(len(row) for row in details.buttons)
    return (
        "Broadcast\n\n"
        f"ID: {details.broadcast_id}\n"
        f"Status: {details.status.value}\n"
        f"Content: {details.content_type.value}\n"
        f"Created: {_format_datetime(details.created_at)}\n"
        f"Started: {_format_datetime(details.started_at)}\n"
        f"Completed: {_format_datetime(details.completed_at)}\n"
        f"Recipients: {details.total_count}\n"
        f"Sent: {details.sent_count}\n"
        f"Failed: {details.failed_count}\n"
        f"Blocked: {details.blocked_count}\n"
        f"Other errors: {details.other_failed_count}\n"
        f"Attempts: {details.attempts}\n"
        f"Buttons: {button_count}"
    )


def _broadcast_progress_text(progress: BroadcastProgress) -> str:
    return (
        "Broadcast progress\n\n"
        f"ID: {progress.broadcast_id}\n"
        f"Status: {progress.status.value}\n"
        f"Total: {progress.total_count}\n"
        f"Sent: {progress.sent_count}\n"
        f"Failed: {progress.failed_count}\n"
        f"Remaining: {progress.remaining_count}\n"
        f"Progress: {progress.progress_percent:.1f}%"
    )


def _admin_logs_text(page: AdminLogPage) -> str:
    if not page.items:
        return "Admin logs\n\nNo events recorded."
    rows = []
    for item in page.items:
        actor = str(item.telegram_id) if item.telegram_id is not None else "system"
        rows.append(
            f"{_format_datetime(item.created_at)} - {item.event_type.value} - {actor}"
        )
    return f"Admin logs - page {page.page + 1}\n\n" + "\n".join(rows)


def _content_prompt(content_type: BroadcastContentType) -> str:
    prompts = {
        BroadcastContentType.TEXT: "Send the broadcast text.",
        BroadcastContentType.PHOTO: "Send a photo with an optional caption.",
        BroadcastContentType.VIDEO: "Send a video with an optional caption.",
        BroadcastContentType.ANIMATION: "Send a GIF/animation with an optional caption.",
        BroadcastContentType.DOCUMENT: "Send a document with an optional caption.",
    }
    return prompts[content_type]


async def _save_draft(state: FSMContext, draft: BroadcastDraft) -> None:
    await state.update_data({_DRAFT_KEY: draft.model_dump(mode="json")})


async def _load_draft(state: FSMContext) -> BroadcastDraft | None:
    payload = (await state.get_data()).get(_DRAFT_KEY)
    try:
        return BroadcastDraft.model_validate(payload)
    except ValidationError:
        return None


def _extract_content(
    message: Message,
    content_type: BroadcastContentType,
) -> tuple[str | None, str | None] | None:
    if content_type is BroadcastContentType.TEXT:
        return (message.html_text, None) if message.text else None
    caption = message.html_text if message.caption else None
    if content_type is BroadcastContentType.PHOTO and message.photo:
        return caption, message.photo[-1].file_id
    if content_type is BroadcastContentType.VIDEO and message.video:
        return caption, message.video.file_id
    if content_type is BroadcastContentType.ANIMATION and message.animation:
        return caption, message.animation.file_id
    if content_type is BroadcastContentType.DOCUMENT and message.document:
        return caption, message.document.file_id
    return None


def _parse_uuid(value: str) -> UUID | None:
    try:
        return UUID(value)
    except ValueError:
        return None


async def _render_dashboard(
    message: Message,
    analytics: AnalyticsService,
    *,
    edit: bool,
) -> None:
    summary = await analytics.summary()
    text = _dashboard_text(
        summary.total_users,
        summary.active_users,
        summary.blocked_users,
    )
    if edit:
        await message.edit_text(text, reply_markup=admin_menu(), parse_mode=None)
    else:
        await message.answer(text, reply_markup=admin_menu(), parse_mode=None)


def create_admin_router(settings: Settings) -> Router:
    """Create all administrator routes behind one server-side authorization filter."""
    router = Router(name=__name__)
    admin_filter = AdminFilter(settings.admin_ids)
    router.message.filter(admin_filter)
    router.callback_query.filter(admin_filter)

    @router.message(Command("admin"))
    async def admin_handler(
        message: Message,
        state: FSMContext,
        events: EventService,
        analytics: AnalyticsService,
    ) -> None:
        """Open the dashboard and discard only nonpersistent operator drafts."""
        if message.from_user is None:
            return
        await state.clear()
        await events.record_for_telegram_user(EventType.ADMIN_OPENED, message.from_user.id)
        await _render_dashboard(message, analytics, edit=False)

    @router.message(Command("cancel"))
    async def cancel_handler(message: Message, state: FSMContext) -> None:
        """Cancel any administrator FSM flow without creating persistent drafts."""
        await state.clear()
        await message.answer("Operation cancelled.", reply_markup=admin_menu())

    @router.message(Command("stats"))
    async def stats_handler(message: Message, analytics: AnalyticsService) -> None:
        """Return detailed SQL-backed user statistics."""
        if not settings.feature_analytics:
            await message.answer("Analytics is disabled.")
            return
        await message.answer(
            _user_statistics_text(await analytics.user_statistics()),
            reply_markup=admin_menu(),
            parse_mode=None,
        )

    @router.message(Command("broadcast"))
    async def broadcast_command(
        message: Message,
        state: FSMContext,
        broadcast_composer: BroadcastComposerService,
    ) -> None:
        """Open or preload the composer without ever bypassing confirmation."""
        if not settings.feature_broadcasts:
            await message.answer("Broadcasts are disabled.")
            return
        await state.clear()
        text = (message.text or "").partition(" ")[2].strip()
        if not text:
            await message.answer(
                "Choose a broadcast content type.",
                reply_markup=broadcast_content_types(),
            )
            return
        try:
            draft = broadcast_composer.set_content(
                broadcast_composer.start(BroadcastContentType.TEXT),
                text=text,
            )
        except ValueError as exc:
            await message.answer(str(exc))
            return
        await _save_draft(state, draft)
        await state.set_state(BroadcastComposerStates.composing)
        await message.answer(
            "Text loaded. Preview and explicit confirmation are still required.",
            reply_markup=composer_menu(draft),
        )

    @router.callback_query(AdminCallback.filter(F.action == AdminAction.BACK))
    async def admin_back(
        callback: CallbackQuery,
        state: FSMContext,
        analytics: AnalyticsService,
    ) -> None:
        await callback.answer()
        await state.clear()
        if isinstance(callback.message, Message):
            await _render_dashboard(callback.message, analytics, edit=True)

    @router.callback_query(AdminCallback.filter(F.action == AdminAction.STATISTICS))
    async def statistics_callback(
        callback: CallbackQuery,
        analytics: AnalyticsService,
    ) -> None:
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _user_statistics_text(await analytics.user_statistics()),
                reply_markup=admin_menu(),
                parse_mode=None,
            )

    @router.callback_query(AdminCallback.filter(F.action == AdminAction.SETTINGS))
    @router.callback_query(SettingsCallback.filter(F.action == SettingsAction.MENU))
    async def settings_callback(
        callback: CallbackQuery,
        state: FSMContext,
        bot_settings: BotSettingsService,
    ) -> None:
        await callback.answer()
        await state.clear()
        current = await bot_settings.get()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _settings_text(current),
                reply_markup=settings_menu(current),
                parse_mode=None,
            )

    @router.callback_query(
        SettingsCallback.filter(F.action == SettingsAction.SUBSCRIPTION)
    )
    async def subscription_settings_callback(
        callback: CallbackQuery,
        bot_settings: BotSettingsService,
    ) -> None:
        await callback.answer()
        current = await bot_settings.get()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _subscription_settings_text(current),
                reply_markup=subscription_settings_menu(current),
                parse_mode=None,
            )

    @router.callback_query(
        SettingsCallback.filter(F.action == SettingsAction.TOGGLE_SUBSCRIPTION)
    )
    async def toggle_subscription_callback(
        callback: CallbackQuery,
        bot_settings: BotSettingsService,
    ) -> None:
        try:
            updated = await bot_settings.toggle_subscription_required(
                callback.from_user.id
            )
        except ConfigurationError:
            await callback.answer(
                "Configure a valid channel ID and URL before enabling subscription.",
                show_alert=True,
            )
            return
        await callback.answer("Setting updated.")
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _subscription_settings_text(updated),
                reply_markup=subscription_settings_menu(updated),
                parse_mode=None,
            )

    @router.callback_query(
        SettingsCallback.filter(F.action == SettingsAction.TOGGLE_NOTIFICATIONS)
    )
    async def toggle_notifications_callback(
        callback: CallbackQuery,
        bot_settings: BotSettingsService,
    ) -> None:
        updated = await bot_settings.toggle_new_user_notifications(callback.from_user.id)
        await callback.answer("Setting updated.")
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _settings_text(updated),
                reply_markup=settings_menu(updated),
                parse_mode=None,
            )

    @router.callback_query(
        SettingsCallback.filter(F.action == SettingsAction.CHANGE_CHANNEL)
    )
    async def change_channel_callback(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        await state.clear()
        await state.set_state(SettingsEditStates.awaiting_channel_id)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.answer(
                "Enter the numeric channel ID or public @username.",
                reply_markup=settings_cancel(),
            )

    @router.message(SettingsEditStates.awaiting_channel_id)
    async def receive_channel_id(message: Message, state: FSMContext) -> None:
        value = (message.text or "").strip()
        if not value:
            await message.answer("Channel ID cannot be empty.")
            return
        await state.update_data({_CHANNEL_ID_KEY: value})
        await state.set_state(SettingsEditStates.awaiting_channel_url)
        await message.answer(
            "Enter the HTTPS channel URL.",
            reply_markup=settings_cancel(),
        )

    @router.message(SettingsEditStates.awaiting_channel_url)
    async def receive_channel_url(
        message: Message,
        state: FSMContext,
        bot_settings: BotSettingsService,
    ) -> None:
        data = await state.get_data()
        channel_id = data.get(_CHANNEL_ID_KEY)
        channel_url = (message.text or "").strip()
        if not isinstance(channel_id, (int, str)):
            await state.clear()
            await message.answer("The channel draft expired. Start again.")
            return
        try:
            normalized_id, normalized_url = bot_settings.validate_subscription_channel(
                channel_id, channel_url
            )
        except ValueError as exc:
            await message.answer(f"Invalid channel configuration: {exc}")
            return
        await state.update_data(
            {
                _SETTING_KIND_KEY: "subscription_channel",
                _CHANNEL_ID_KEY: normalized_id,
                _SETTING_VALUE_KEY: normalized_url,
            }
        )
        await state.set_state(SettingsEditStates.awaiting_confirmation)
        await message.answer(
            f"Channel ID: {normalized_id}\nChannel URL: {normalized_url}\n\nSave?",
            reply_markup=settings_confirmation(),
            parse_mode=None,
        )

    async def begin_setting_edit(
        callback: CallbackQuery,
        state: FSMContext,
        setting_kind: str,
        prompt: str,
    ) -> None:
        await state.clear()
        await state.update_data({_SETTING_KIND_KEY: setting_kind})
        await state.set_state(SettingsEditStates.awaiting_value)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.answer(prompt, reply_markup=settings_cancel())

    @router.callback_query(SettingsCallback.filter(F.action == SettingsAction.STORE))
    async def edit_store_callback(callback: CallbackQuery, state: FSMContext) -> None:
        await begin_setting_edit(
            callback,
            state,
            "store_url",
            "Enter the new HTTPS Mini App URL.",
        )

    @router.callback_query(SettingsCallback.filter(F.action == SettingsAction.SUPPORT))
    async def edit_support_callback(callback: CallbackQuery, state: FSMContext) -> None:
        await begin_setting_edit(
            callback,
            state,
            "support_url",
            "Enter an HTTPS support URL or @username.",
        )

    @router.callback_query(SettingsCallback.filter(F.action == SettingsAction.TEXTS))
    async def text_settings_callback(callback: CallbackQuery) -> None:
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                "Choose a message to edit.",
                reply_markup=text_settings_menu(),
            )

    @router.callback_query(
        SettingsCallback.filter(F.action == SettingsAction.EDIT_WELCOME)
    )
    async def edit_welcome_callback(callback: CallbackQuery, state: FSMContext) -> None:
        await begin_setting_edit(
            callback,
            state,
            "welcome_message",
            "Enter the new welcome message.",
        )

    @router.callback_query(
        SettingsCallback.filter(F.action == SettingsAction.EDIT_INFORMATION)
    )
    async def edit_information_callback(
        callback: CallbackQuery, state: FSMContext
    ) -> None:
        await begin_setting_edit(
            callback,
            state,
            "information_message",
            "Enter the new information message.",
        )

    @router.callback_query(
        SettingsCallback.filter(F.action == SettingsAction.EDIT_SUBSCRIPTION)
    )
    async def edit_subscription_message_callback(
        callback: CallbackQuery, state: FSMContext
    ) -> None:
        await begin_setting_edit(
            callback,
            state,
            "subscription_message",
            "Enter the new subscription gate message.",
        )

    @router.message(SettingsEditStates.awaiting_value)
    async def receive_setting_value(
        message: Message,
        state: FSMContext,
        bot_settings: BotSettingsService,
    ) -> None:
        data = await state.get_data()
        setting_kind = data.get(_SETTING_KIND_KEY)
        value = (message.text or "").strip()
        if not isinstance(setting_kind, str):
            await state.clear()
            await message.answer("The setting draft expired. Start again.")
            return
        try:
            if setting_kind == "store_url":
                normalized: str | None = bot_settings.validate_store_url(value)
            elif setting_kind == "support_url":
                normalized = bot_settings.validate_support_url(value)
            else:
                normalized = bot_settings.validate_text(setting_kind, value)
        except ValueError as exc:
            await message.answer(f"Invalid value: {exc}")
            return
        await state.update_data({_SETTING_VALUE_KEY: normalized})
        await state.set_state(SettingsEditStates.awaiting_confirmation)
        await message.answer(
            f"Preview\n\n{normalized or 'Not set'}\n\nSave?",
            reply_markup=settings_confirmation(),
            parse_mode=None,
        )

    @router.callback_query(SettingsCallback.filter(F.action == SettingsAction.CONFIRM))
    async def confirm_setting_callback(
        callback: CallbackQuery,
        state: FSMContext,
        bot_settings: BotSettingsService,
    ) -> None:
        if await state.get_state() != SettingsEditStates.awaiting_confirmation.state:
            await callback.answer("This settings draft has expired.", show_alert=True)
            return
        data = await state.get_data()
        setting_kind = data.get(_SETTING_KIND_KEY)
        value = data.get(_SETTING_VALUE_KEY)
        try:
            if setting_kind == "subscription_channel":
                channel_id = data.get(_CHANNEL_ID_KEY)
                if not isinstance(channel_id, (int, str)) or not isinstance(value, str):
                    raise ValueError("Invalid channel draft")
                updated = await bot_settings.update_subscription_channel(
                    channel_id,
                    value,
                    callback.from_user.id,
                )
            elif setting_kind == "store_url" and isinstance(value, str):
                updated = await bot_settings.update_store_url(value, callback.from_user.id)
            elif setting_kind == "support_url" and isinstance(value, str):
                updated = await bot_settings.update_support_url(value, callback.from_user.id)
            elif isinstance(setting_kind, str) and isinstance(value, str):
                updated = await bot_settings.update_text(
                    setting_kind,
                    value,
                    callback.from_user.id,
                )
            else:
                raise ValueError("Invalid settings draft")
        except (ConfigurationError, ValueError) as exc:
            await callback.answer(str(exc), show_alert=True)
            return
        await state.clear()
        await callback.answer("Setting updated.")
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _settings_text(updated),
                reply_markup=settings_menu(updated),
                parse_mode=None,
            )

    @router.callback_query(SettingsCallback.filter(F.action == SettingsAction.CANCEL))
    async def cancel_setting_callback(
        callback: CallbackQuery,
        state: FSMContext,
        bot_settings: BotSettingsService,
    ) -> None:
        await state.clear()
        current = await bot_settings.get()
        await callback.answer("Changes discarded.")
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _settings_text(current),
                reply_markup=settings_menu(current),
                parse_mode=None,
            )

    @router.callback_query(AdminCallback.filter(F.action == AdminAction.USERS))
    @router.callback_query(UserCallback.filter(F.action == UserAction.MENU))
    async def users_callback(
        callback: CallbackQuery,
        state: FSMContext,
        analytics: AnalyticsService,
    ) -> None:
        await state.clear()
        statistics = await analytics.user_statistics()
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                f"Users\n\nTotal: {statistics.total_users}\n"
                f"Blocked: {statistics.blocked_users}",
                reply_markup=users_menu(),
                parse_mode=None,
            )

    @router.callback_query(UserCallback.filter(F.action == UserAction.RECENT))
    async def recent_users_callback(
        callback: CallbackQuery,
        callback_data: UserCallback,
        user_service: UserService,
    ) -> None:
        page = await user_service.list_users(callback_data.page)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _user_page_text(page, "Recent users"),
                reply_markup=user_page_menu(page, UserAction.RECENT),
                parse_mode=None,
            )

    @router.callback_query(UserCallback.filter(F.action == UserAction.BLOCKED))
    async def blocked_users_callback(
        callback: CallbackQuery,
        callback_data: UserCallback,
        user_service: UserService,
    ) -> None:
        page = await user_service.list_users(callback_data.page, blocked_only=True)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _user_page_text(page, "Blocked users"),
                reply_markup=user_page_menu(page, UserAction.BLOCKED),
                parse_mode=None,
            )

    @router.callback_query(UserCallback.filter(F.action == UserAction.SEARCH))
    async def begin_user_search(callback: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await state.set_state(UserSearchStates.awaiting_query)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.answer(
                "Enter a Telegram ID, @username, or first-name prefix.",
                reply_markup=user_search_cancel(),
            )

    @router.message(UserSearchStates.awaiting_query)
    async def receive_user_search(
        message: Message,
        state: FSMContext,
        user_service: UserService,
    ) -> None:
        if message.from_user is None:
            return
        query = (message.text or "").strip()
        try:
            page = await user_service.search_users(query, 0, message.from_user.id)
        except ValueError as exc:
            await message.answer(str(exc))
            return
        await state.update_data({_SEARCH_QUERY_KEY: query})
        await state.set_state(UserSearchStates.browsing_results)
        await message.answer(
            _user_page_text(page, "Search results"),
            reply_markup=user_page_menu(
                page,
                UserAction.SEARCH_PAGE,
                search_results=True,
            ),
            parse_mode=None,
        )

    @router.callback_query(UserCallback.filter(F.action == UserAction.SEARCH_PAGE))
    async def search_page_callback(
        callback: CallbackQuery,
        callback_data: UserCallback,
        state: FSMContext,
        user_service: UserService,
    ) -> None:
        query = (await state.get_data()).get(_SEARCH_QUERY_KEY)
        if not isinstance(query, str):
            await callback.answer("The search has expired. Start again.", show_alert=True)
            return
        page = await user_service.search_users(
            query,
            callback_data.page,
            callback.from_user.id,
        )
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _user_page_text(page, "Search results"),
                reply_markup=user_page_menu(
                    page,
                    UserAction.SEARCH_PAGE,
                    search_results=True,
                ),
                parse_mode=None,
            )

    @router.callback_query(UserCallback.filter(F.action == UserAction.PROFILE))
    async def user_profile_callback(
        callback: CallbackQuery,
        callback_data: UserCallback,
        user_service: UserService,
    ) -> None:
        user_id = _parse_uuid(callback_data.user_id)
        profile = await user_service.profile(user_id) if user_id is not None else None
        if profile is None:
            await callback.answer("User not found.", show_alert=True)
            return
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _user_profile_text(profile),
                reply_markup=user_profile_menu(str(profile.user_id)),
                parse_mode=None,
            )

    @router.callback_query(UserCallback.filter(F.action == UserAction.ACTIVITY))
    async def user_activity_callback(
        callback: CallbackQuery,
        callback_data: UserCallback,
        user_service: UserService,
    ) -> None:
        user_id = _parse_uuid(callback_data.user_id)
        if user_id is None:
            await callback.answer("Invalid user identifier.", show_alert=True)
            return
        activity = await user_service.recent_activity(user_id)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _activity_text(activity),
                reply_markup=user_profile_menu(str(user_id)),
                parse_mode=None,
            )

    @router.callback_query(AdminCallback.filter(F.action == AdminAction.LOGS))
    async def logs_callback(callback: CallbackQuery, events: EventService) -> None:
        page = await events.admin_logs(0)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _admin_logs_text(page),
                reply_markup=logs_menu(page),
                parse_mode=None,
            )

    @router.callback_query(LogCallback.filter())
    async def logs_page_callback(
        callback: CallbackQuery,
        callback_data: LogCallback,
        events: EventService,
    ) -> None:
        page = await events.admin_logs(callback_data.page)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _admin_logs_text(page),
                reply_markup=logs_menu(page),
                parse_mode=None,
            )

    @router.callback_query(AdminCallback.filter(F.action == AdminAction.BROADCASTS))
    @router.callback_query(BroadcastCallback.filter(F.action == BroadcastAction.MENU))
    async def broadcasts_callback(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        await state.clear()
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                "Broadcasts",
                reply_markup=broadcast_menu(),
            )

    @router.callback_query(BroadcastCallback.filter(F.action == BroadcastAction.NEW))
    async def new_broadcast_callback(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        if not settings.feature_broadcasts:
            await callback.answer("Broadcasts are disabled.", show_alert=True)
            return
        await state.clear()
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                "Choose a broadcast content type.",
                reply_markup=broadcast_content_types(),
            )

    @router.callback_query(BroadcastContentCallback.filter())
    async def choose_broadcast_content(
        callback: CallbackQuery,
        callback_data: BroadcastContentCallback,
        state: FSMContext,
        broadcast_composer: BroadcastComposerService,
    ) -> None:
        try:
            content_type = BroadcastContentType(callback_data.content_type)
        except ValueError:
            await callback.answer("Unsupported content type.", show_alert=True)
            return
        draft = broadcast_composer.start(content_type)
        await _save_draft(state, draft)
        await state.set_state(BroadcastComposerStates.awaiting_content)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.answer(
                _content_prompt(content_type),
                reply_markup=composer_cancel(),
            )

    @router.message(BroadcastComposerStates.awaiting_content)
    async def receive_broadcast_content(
        message: Message,
        state: FSMContext,
        broadcast_composer: BroadcastComposerService,
    ) -> None:
        draft = await _load_draft(state)
        if draft is None:
            await state.clear()
            await message.answer("The broadcast draft expired. Start again.")
            return
        content = _extract_content(message, draft.content_type)
        if content is None:
            await message.answer(_content_prompt(draft.content_type))
            return
        try:
            updated = broadcast_composer.set_content(
                draft,
                text=content[0],
                file_id=content[1],
            )
        except ValueError as exc:
            await message.answer(str(exc))
            return
        await _save_draft(state, updated)
        await state.set_state(BroadcastComposerStates.composing)
        await message.answer(
            "Content ready.",
            reply_markup=composer_menu(updated),
        )

    @router.callback_query(
        BroadcastCallback.filter(F.action == BroadcastAction.EDIT_CONTENT)
    )
    async def edit_broadcast_content(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        draft = await _load_draft(state)
        if draft is None:
            await callback.answer("The draft expired.", show_alert=True)
            return
        await state.set_state(BroadcastComposerStates.awaiting_content_edit)
        await callback.answer()
        if isinstance(callback.message, Message):
            label = "text" if draft.content_type is BroadcastContentType.TEXT else "caption"
            await callback.message.answer(
                f"Send the replacement {label}.",
                reply_markup=composer_cancel(),
            )

    @router.message(BroadcastComposerStates.awaiting_content_edit)
    async def receive_content_edit(
        message: Message,
        state: FSMContext,
        broadcast_composer: BroadcastComposerService,
    ) -> None:
        draft = await _load_draft(state)
        if draft is None:
            await state.clear()
            await message.answer("The draft expired. Start again.")
            return
        value = message.html_text if message.text else None
        if draft.content_type is not BroadcastContentType.TEXT and message.text == "-":
            value = None
        try:
            updated = broadcast_composer.update_text(draft, value)
        except ValueError as exc:
            await message.answer(str(exc))
            return
        await _save_draft(state, updated)
        await state.set_state(BroadcastComposerStates.composing)
        await message.answer("Content updated.", reply_markup=composer_menu(updated))

    @router.callback_query(BroadcastCallback.filter(F.action == BroadcastAction.ADD_BUTTON))
    async def add_button_callback(callback: CallbackQuery, state: FSMContext) -> None:
        if await _load_draft(state) is None:
            await callback.answer("The draft expired.", show_alert=True)
            return
        await state.set_state(ButtonBuilderStates.awaiting_text)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.answer(
                "Enter the button text.",
                reply_markup=button_builder_cancel(),
            )

    @router.message(ButtonBuilderStates.awaiting_text)
    async def receive_button_text(message: Message, state: FSMContext) -> None:
        value = (message.text or "").strip()
        if not value:
            await message.answer("Button text cannot be empty.")
            return
        await state.update_data({_BUTTON_TEXT_KEY: value})
        await state.set_state(ButtonBuilderStates.awaiting_url)
        await message.answer(
            "Enter the HTTPS button URL.",
            reply_markup=button_builder_cancel(),
        )

    @router.message(ButtonBuilderStates.awaiting_url)
    async def receive_button_url(
        message: Message,
        state: FSMContext,
        broadcast_composer: BroadcastComposerService,
    ) -> None:
        data = await state.get_data()
        button_text = data.get(_BUTTON_TEXT_KEY)
        draft = await _load_draft(state)
        if not isinstance(button_text, str) or draft is None:
            await state.clear()
            await message.answer("The button draft expired. Start again.")
            return
        value = (message.text or "").strip()
        try:
            candidate = broadcast_composer.add_button(
                draft,
                text=button_text,
                url=value,
                same_row=False,
            )
        except ValueError as exc:
            await message.answer(str(exc))
            return
        added = candidate.buttons[-1][-1]
        await state.update_data(button_url=added.url)
        await state.set_state(ButtonBuilderStates.choosing_row)
        await message.answer(
            "Choose where to place the button.",
            reply_markup=button_row_placement(bool(draft.buttons)),
        )

    @router.callback_query(
        ButtonBuilderCallback.filter(
            F.action.in_({ButtonBuilderAction.SAME_ROW, ButtonBuilderAction.NEW_ROW})
        )
    )
    async def place_button_callback(
        callback: CallbackQuery,
        callback_data: ButtonBuilderCallback,
        state: FSMContext,
        broadcast_composer: BroadcastComposerService,
    ) -> None:
        data = await state.get_data()
        draft = await _load_draft(state)
        button_text = data.get(_BUTTON_TEXT_KEY)
        button_url = data.get("button_url")
        if draft is None or not isinstance(button_text, str) or not isinstance(
            button_url, str
        ):
            await callback.answer("The button draft expired.", show_alert=True)
            return
        try:
            updated = broadcast_composer.add_button(
                draft,
                text=button_text,
                url=button_url,
                same_row=callback_data.action is ButtonBuilderAction.SAME_ROW,
            )
        except ValueError as exc:
            await callback.answer(str(exc), show_alert=True)
            return
        await _save_draft(state, updated)
        await state.set_state(BroadcastComposerStates.composing)
        await callback.answer("Button added.")
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                "Button added.",
                reply_markup=composer_menu(updated),
            )

    @router.callback_query(
        BroadcastCallback.filter(F.action == BroadcastAction.MANAGE_BUTTONS)
    )
    async def manage_buttons_callback(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        draft = await _load_draft(state)
        if draft is None or not draft.buttons:
            await callback.answer("There are no buttons to manage.", show_alert=True)
            return
        await state.set_state(ButtonBuilderStates.managing)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                "Choose a button.",
                reply_markup=manage_buttons_menu(draft),
            )

    @router.callback_query(
        ButtonBuilderCallback.filter(F.action == ButtonBuilderAction.SELECT)
    )
    async def select_button_callback(
        callback: CallbackQuery,
        callback_data: ButtonBuilderCallback,
        state: FSMContext,
        broadcast_composer: BroadcastComposerService,
    ) -> None:
        draft = await _load_draft(state)
        if draft is None:
            await callback.answer("The draft expired.", show_alert=True)
            return
        try:
            button = broadcast_composer.button(draft, callback_data.index)
        except ValueError as exc:
            await callback.answer(str(exc), show_alert=True)
            return
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                f"Button: {button.text}\nURL: {button.url}",
                reply_markup=selected_button_menu(callback_data.index),
                parse_mode=None,
            )

    @router.callback_query(
        ButtonBuilderCallback.filter(F.action == ButtonBuilderAction.EDIT)
    )
    async def edit_button_callback(
        callback: CallbackQuery,
        callback_data: ButtonBuilderCallback,
        state: FSMContext,
    ) -> None:
        await state.update_data({_BUTTON_INDEX_KEY: callback_data.index})
        await state.set_state(ButtonBuilderStates.awaiting_edit_text)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.answer(
                "Enter the replacement button text.",
                reply_markup=button_builder_cancel(),
            )

    @router.message(ButtonBuilderStates.awaiting_edit_text)
    async def receive_edited_button_text(message: Message, state: FSMContext) -> None:
        value = (message.text or "").strip()
        if not value:
            await message.answer("Button text cannot be empty.")
            return
        await state.update_data({_BUTTON_TEXT_KEY: value})
        await state.set_state(ButtonBuilderStates.awaiting_edit_url)
        await message.answer(
            "Enter the replacement HTTPS URL.",
            reply_markup=button_builder_cancel(),
        )

    @router.message(ButtonBuilderStates.awaiting_edit_url)
    async def receive_edited_button_url(
        message: Message,
        state: FSMContext,
        broadcast_composer: BroadcastComposerService,
    ) -> None:
        data = await state.get_data()
        draft = await _load_draft(state)
        index = data.get(_BUTTON_INDEX_KEY)
        text = data.get(_BUTTON_TEXT_KEY)
        if draft is None or not isinstance(index, int) or not isinstance(text, str):
            await state.clear()
            await message.answer("The button draft expired. Start again.")
            return
        try:
            updated = broadcast_composer.edit_button(
                draft,
                index,
                text=text,
                url=(message.text or "").strip(),
            )
        except ValueError as exc:
            await message.answer(str(exc))
            return
        await _save_draft(state, updated)
        await state.set_state(ButtonBuilderStates.managing)
        await message.answer(
            "Button updated.",
            reply_markup=manage_buttons_menu(updated),
        )

    @router.callback_query(
        ButtonBuilderCallback.filter(
            F.action.in_(
                {
                    ButtonBuilderAction.REMOVE,
                    ButtonBuilderAction.MOVE_UP,
                    ButtonBuilderAction.MOVE_DOWN,
                }
            )
        )
    )
    async def mutate_button_callback(
        callback: CallbackQuery,
        callback_data: ButtonBuilderCallback,
        state: FSMContext,
        broadcast_composer: BroadcastComposerService,
    ) -> None:
        draft = await _load_draft(state)
        if draft is None:
            await callback.answer("The draft expired.", show_alert=True)
            return
        try:
            if callback_data.action is ButtonBuilderAction.REMOVE:
                updated = broadcast_composer.remove_button(draft, callback_data.index)
            else:
                direction = (
                    -1
                    if callback_data.action is ButtonBuilderAction.MOVE_UP
                    else 1
                )
                updated = broadcast_composer.move_button(
                    draft,
                    callback_data.index,
                    direction,
                )
        except ValueError as exc:
            await callback.answer(str(exc), show_alert=True)
            return
        await _save_draft(state, updated)
        await state.set_state(ButtonBuilderStates.managing)
        await callback.answer("Button layout updated.")
        if isinstance(callback.message, Message):
            if updated.buttons:
                await callback.message.edit_text(
                    "Choose a button.",
                    reply_markup=manage_buttons_menu(updated),
                )
            else:
                await state.set_state(BroadcastComposerStates.composing)
                await callback.message.edit_text(
                    "No buttons configured.",
                    reply_markup=composer_menu(updated),
                )

    @router.callback_query(
        ButtonBuilderCallback.filter(
            F.action.in_({ButtonBuilderAction.DONE, ButtonBuilderAction.CANCEL})
        )
    )
    async def finish_button_builder(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        draft = await _load_draft(state)
        if draft is None:
            await state.clear()
            await callback.answer("The draft expired.", show_alert=True)
            return
        await state.set_state(BroadcastComposerStates.composing)
        await callback.answer("Button builder closed.")
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                "Broadcast composer",
                reply_markup=composer_menu(draft),
            )

    @router.callback_query(BroadcastCallback.filter(F.action == BroadcastAction.PREVIEW))
    async def preview_broadcast_callback(
        callback: CallbackQuery,
        state: FSMContext,
        broadcast_composer: BroadcastComposerService,
        broadcast_service: BroadcastService,
    ) -> None:
        draft = await _load_draft(state)
        if draft is None:
            await callback.answer("The draft expired.", show_alert=True)
            return
        try:
            request = broadcast_composer.build(draft)
        except ValueError as exc:
            await callback.answer(str(exc), show_alert=True)
            return
        outcome = await broadcast_service.preview(callback.from_user.id, request)
        if not outcome.delivered:
            await callback.answer(
                "Telegram rejected the preview. Check the content and formatting.",
                show_alert=True,
            )
            return
        audience = await broadcast_service.audience()
        await state.set_state(BroadcastComposerStates.awaiting_confirmation)
        await callback.answer("Preview sent.")
        if isinstance(callback.message, Message):
            warning = (
                "\n\nWARNING: This is a large audience. Review the preview carefully."
                if audience.is_large
                else ""
            )
            await callback.message.answer(
                "Send this broadcast to all active users?\n\n"
                f"Current eligible recipients: {audience.recipient_count}."
                " The final snapshot is created when you confirm."
                f"{warning}",
                reply_markup=broadcast_confirmation(),
            )

    @router.callback_query(
        BroadcastCallback.filter(F.action == BroadcastAction.BACK_TO_COMPOSER)
    )
    async def back_to_composer_callback(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        draft = await _load_draft(state)
        if draft is None:
            await callback.answer("The draft expired.", show_alert=True)
            return
        await state.set_state(BroadcastComposerStates.composing)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                "Broadcast composer",
                reply_markup=composer_menu(draft),
            )

    @router.callback_query(
        BroadcastCallback.filter(F.action == BroadcastAction.SEND),
        BroadcastComposerStates.awaiting_confirmation,
    )
    async def confirm_broadcast_callback(
        callback: CallbackQuery,
        state: FSMContext,
        broadcast_composer: BroadcastComposerService,
        broadcast_service: BroadcastService,
    ) -> None:
        draft = await _load_draft(state)
        if draft is None:
            await state.clear()
            await callback.answer("The draft expired.", show_alert=True)
            return
        try:
            broadcast_id = await broadcast_service.create(
                callback.from_user.id,
                broadcast_composer.build(draft),
            )
        except (BroadcastError, ValueError) as exc:
            await callback.answer(str(exc), show_alert=True)
            return
        await state.clear()
        await callback.answer("Broadcast queued.")
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                f"Broadcast queued.\n\nID: {broadcast_id}",
                reply_markup=broadcast_details_menu(str(broadcast_id), cancellable=True),
                parse_mode=None,
            )

    @router.callback_query(
        BroadcastCallback.filter(F.action == BroadcastAction.CANCEL_COMPOSER)
    )
    async def cancel_composer_callback(
        callback: CallbackQuery,
        state: FSMContext,
    ) -> None:
        await state.clear()
        await callback.answer("Draft discarded.")
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                "Broadcasts",
                reply_markup=broadcast_menu(),
            )

    @router.callback_query(BroadcastCallback.filter(F.action == BroadcastAction.HISTORY))
    async def broadcast_history_callback(
        callback: CallbackQuery,
        callback_data: BroadcastCallback,
        broadcast_service: BroadcastService,
    ) -> None:
        page = await broadcast_service.history(callback_data.page)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _broadcast_history_text(page),
                reply_markup=broadcast_history_menu(page),
                parse_mode=None,
            )

    @router.callback_query(
        BroadcastCallback.filter(F.action == BroadcastAction.STATISTICS)
    )
    async def broadcast_statistics_callback(
        callback: CallbackQuery,
        analytics: AnalyticsService,
    ) -> None:
        statistics = await analytics.broadcast_statistics()
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _broadcast_statistics_text(statistics),
                reply_markup=broadcast_menu(),
                parse_mode=None,
            )

    @router.callback_query(BroadcastCallback.filter(F.action == BroadcastAction.DETAILS))
    async def broadcast_details_callback(
        callback: CallbackQuery,
        callback_data: BroadcastCallback,
        broadcast_service: BroadcastService,
    ) -> None:
        broadcast_id = _parse_uuid(callback_data.broadcast_id)
        details = (
            await broadcast_service.details(broadcast_id)
            if broadcast_id is not None
            else None
        )
        if details is None:
            await callback.answer("Broadcast not found.", show_alert=True)
            return
        cancellable = details.status is BroadcastStatus.PENDING
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _broadcast_details_text(details),
                reply_markup=broadcast_details_menu(
                    str(details.broadcast_id),
                    cancellable=cancellable,
                ),
                parse_mode=None,
            )

    @router.callback_query(BroadcastCallback.filter(F.action == BroadcastAction.PROGRESS))
    async def broadcast_progress_callback(
        callback: CallbackQuery,
        callback_data: BroadcastCallback,
        broadcast_service: BroadcastService,
    ) -> None:
        broadcast_id = _parse_uuid(callback_data.broadcast_id)
        progress = (
            await broadcast_service.progress(broadcast_id)
            if broadcast_id is not None
            else None
        )
        if progress is None:
            await callback.answer("Broadcast not found.", show_alert=True)
            return
        cancellable = progress.status is BroadcastStatus.PENDING
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                _broadcast_progress_text(progress),
                reply_markup=broadcast_details_menu(
                    str(progress.broadcast_id),
                    cancellable=cancellable,
                ),
                parse_mode=None,
            )

    @router.callback_query(
        BroadcastCallback.filter(F.action == BroadcastAction.CANCEL_JOB)
    )
    async def cancel_broadcast_job_callback(
        callback: CallbackQuery,
        callback_data: BroadcastCallback,
        broadcast_service: BroadcastService,
    ) -> None:
        broadcast_id = _parse_uuid(callback_data.broadcast_id)
        if broadcast_id is None:
            await callback.answer("Invalid broadcast identifier.", show_alert=True)
            return
        cancelled = await broadcast_service.cancel(broadcast_id, callback.from_user.id)
        if not cancelled:
            await callback.answer(
                "Only queued broadcasts can be cancelled.",
                show_alert=True,
            )
            return
        await callback.answer("Broadcast cancelled.")
        details = await broadcast_service.details(broadcast_id)
        if isinstance(callback.message, Message) and details is not None:
            await callback.message.edit_text(
                _broadcast_details_text(details),
                reply_markup=broadcast_details_menu(
                    str(details.broadcast_id),
                    cancellable=False,
                ),
                parse_mode=None,
            )

    return router
