"""Administrator notification use cases."""

from datetime import UTC
from html import escape

import structlog

from app.core.types import TelegramGateway
from app.services.user_service import UserRegistrationResult

logger = structlog.get_logger(__name__)


class NotificationService:
    """Deliver operational notifications without holding database transactions."""

    def __init__(self, telegram: TelegramGateway, admin_ids: tuple[int, ...]) -> None:
        self._telegram = telegram
        self._admin_ids = admin_ids

    async def notify_new_user(self, user: UserRegistrationResult) -> int:
        """Notify every configured administrator and isolate individual failures."""
        name = " ".join(
            escape(part) for part in (user.first_name, user.last_name) if part
        ) or "Not provided"
        username = f"@{escape(user.username)}" if user.username else "Not provided"
        registered_at = user.registered_at
        if registered_at.tzinfo is None:
            registered_at = registered_at.replace(tzinfo=UTC)
        text = (
            "<b>New user</b>\n\n"
            f"Name: {name}\n"
            f"Username: {username}\n"
            f"Telegram ID: <code>{user.telegram_id}</code>\n"
            f"Registered: {registered_at.astimezone(UTC):%d.%m.%Y %H:%M} UTC\n"
            f"Total users: {user.total_users}"
        )
        delivered = 0
        for admin_id in self._admin_ids:
            try:
                if await self._telegram.send_text(admin_id, text):
                    delivered += 1
            except Exception:
                logger.exception(
                    "new_user_notification_failed",
                )
        return delivered
