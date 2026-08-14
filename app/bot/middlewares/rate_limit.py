"""Bounded per-process rate limiting for Telegram update abuse."""

from collections import defaultdict, deque
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from time import monotonic
from typing import Any

import structlog
from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update, User

from app.core.config import Settings

logger = structlog.get_logger(__name__)
_ADMIN_CALLBACK_PREFIXES = (
    "admin:",
    "alog:",
    "aset:",
    "usr:",
    "bc:",
    "bct:",
    "bbtn:",
)
_ADMIN_COMMANDS = {"/admin", "/stats", "/broadcast", "/cancel"}


@dataclass(frozen=True, slots=True)
class RateLimit:
    """One sliding-window limit assigned to a request scope."""

    scope: str
    requests: int


class InMemoryRateLimiter:
    """Apply atomic sliding-window checks with bounded inactive-key retention."""

    def __init__(self, window_seconds: float) -> None:
        if window_seconds <= 0:
            raise ValueError("Rate-limit window must be positive")
        self._window_seconds = window_seconds
        self._requests: defaultdict[tuple[int, str], deque[float]] = defaultdict(deque)
        self._notifications: dict[int, float] = {}
        self._next_cleanup_at = 0.0

    def allow(self, user_id: int, limits: Iterable[RateLimit]) -> bool:
        """Consume all applicable scopes only when every limit permits the request."""
        now = monotonic()
        self._cleanup(now)
        scoped_limits = tuple(limits)
        for limit in scoped_limits:
            timestamps = self._requests[(user_id, limit.scope)]
            self._prune(timestamps, now)
            if len(timestamps) >= limit.requests:
                return False
        for limit in scoped_limits:
            self._requests[(user_id, limit.scope)].append(now)
        return True

    def should_notify(self, user_id: int) -> bool:
        """Allow at most one Telegram rejection response per window."""
        now = monotonic()
        previous = self._notifications.get(user_id)
        if previous is not None and now - previous < self._window_seconds:
            return False
        self._notifications[user_id] = now
        return True

    def _prune(self, timestamps: deque[float], now: float) -> None:
        threshold = now - self._window_seconds
        while timestamps and timestamps[0] <= threshold:
            timestamps.popleft()

    def _cleanup(self, now: float) -> None:
        if now < self._next_cleanup_at:
            return
        for key, timestamps in tuple(self._requests.items()):
            self._prune(timestamps, now)
            if not timestamps:
                self._requests.pop(key, None)
        self._notifications = {
            user_id: timestamp
            for user_id, timestamp in self._notifications.items()
            if now - timestamp < self._window_seconds
        }
        self._next_cleanup_at = now + self._window_seconds


class RateLimitMiddleware(BaseMiddleware):
    """Reject bursts before they trigger database or business-service work."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._limiter = InMemoryRateLimiter(settings.rate_limit_window_seconds)

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        """Apply general and sensitive-scope limits to user-originated updates."""
        actor = data.get("event_from_user")
        if not isinstance(actor, User) or not isinstance(event, Update):
            return await handler(event, data)
        limits = [RateLimit("user", self._settings.rate_limit_user_requests)]
        scope = self._sensitive_scope(event)
        if scope == "admin":
            limits.append(RateLimit(scope, self._settings.rate_limit_admin_requests))
        elif scope is not None:
            limits.append(RateLimit(scope, self._settings.rate_limit_sensitive_requests))
        if self._limiter.allow(actor.id, limits):
            return await handler(event, data)
        logger.warning("telegram_update_rate_limited", scope=scope or "user")
        if self._limiter.should_notify(actor.id):
            if event.callback_query is not None:
                await event.callback_query.answer(
                    "Too many requests. Please wait a moment.", show_alert=True
                )
            elif event.message is not None:
                await event.message.answer("Too many requests. Please wait a moment.")
        return None

    @staticmethod
    def _sensitive_scope(update: Update) -> str | None:
        message_text = update.message.text if update.message is not None else None
        command = (
            message_text.split(maxsplit=1)[0].split("@", maxsplit=1)[0].lower()
            if message_text
            else ""
        )
        if command == "/start":
            return "start"
        if command in _ADMIN_COMMANDS:
            return "admin"
        callback_data = (
            update.callback_query.data if update.callback_query is not None else None
        )
        if callback_data is None:
            return None
        if callback_data.startswith("subscription:"):
            return "subscription"
        if callback_data.startswith(_ADMIN_CALLBACK_PREFIXES):
            return "admin"
        return None
