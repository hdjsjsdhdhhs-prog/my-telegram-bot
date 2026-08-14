"""Inject application services into aiogram handlers."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from app.core.container import ApplicationServices


class DependencyMiddleware(BaseMiddleware):
    """Expose prebuilt dependencies at the Telegram transport boundary."""

    def __init__(self, services: ApplicationServices) -> None:
        self._services = services

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        """Attach framework-independent services to one update context."""
        data.update(
            settings=self._services.settings,
            user_service=self._services.users,
            interaction_service=self._services.interactions,
            bot_settings=self._services.bot_settings,
            events=self._services.events,
            notification_service=self._services.notifications,
            start_service=self._services.starts,
            subscription_service=self._services.subscriptions,
            analytics=self._services.analytics,
            broadcast_service=self._services.broadcasts,
            broadcast_composer=self._services.broadcast_composer,
        )
        return await handler(event, data)
