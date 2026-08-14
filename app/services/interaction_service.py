"""Orchestration for every Telegram user interaction."""

from app.services.notification_service import NotificationService
from app.services.settings_service import BotSettingsService
from app.services.user_service import TelegramUserData, UserRegistrationResult, UserService


class UserInteractionService:
    """Persist a Telegram actor and run first-registration side effects."""

    def __init__(
        self,
        users: UserService,
        settings: BotSettingsService,
        notifications: NotificationService,
    ) -> None:
        self._users = users
        self._settings = settings
        self._notifications = notifications

    async def register(self, data: TelegramUserData) -> UserRegistrationResult:
        """Track activity and notify administrators only after the first insertion."""
        result = await self._users.register(data)
        if result.is_new:
            settings = await self._settings.get()
            if settings.new_user_notifications_enabled:
                await self._notifications.notify_new_user(result)
        return result
