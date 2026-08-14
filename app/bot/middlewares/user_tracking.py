"""Persist the Telegram actor behind every user-originated update."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, User

from app.services.interaction_service import UserInteractionService
from app.services.user_service import TelegramUserData


class UserTrackingMiddleware(BaseMiddleware):
    """Track every Telegram user before dispatching to a handler."""

    def __init__(self, interactions: UserInteractionService) -> None:
        self._interactions = interactions

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        """Persist the framework-provided event actor when one exists."""
        actor = data.get("event_from_user")
        if isinstance(actor, User):
            data["user_registration"] = await self._interactions.register(
                TelegramUserData(
                    telegram_id=actor.id,
                    username=actor.username,
                    first_name=actor.first_name,
                    last_name=actor.last_name,
                    language_code=actor.language_code,
                    is_bot=actor.is_bot,
                )
            )
        return await handler(event, data)
