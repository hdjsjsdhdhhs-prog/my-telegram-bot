"""Mandatory channel subscription policy."""

from dataclasses import dataclass
from datetime import UTC, datetime

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import SubscriptionVerificationError, UserNotSubscribedError
from app.core.types import TelegramGateway
from app.database.session import session_scope
from app.enums import EventType, SubscriptionStatus
from app.repositories.events import EventRepository
from app.repositories.users import UserRepository
from app.schemas.settings import BotSettingsData
from app.services.settings_service import BotSettingsService

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class SubscriptionDecision:
    """Current access result based on a live Telegram check when required."""

    settings: BotSettingsData
    subscribed: bool
    verification_failed: bool = False

    @property
    def allowed(self) -> bool:
        """Return whether the user may access the main menu."""
        return not self.settings.subscription_required or self.subscribed


class SubscriptionService:
    """Validate live membership and persist only an analytics snapshot."""

    def __init__(
        self,
        gateway: TelegramGateway,
        session_factory: async_sessionmaker[AsyncSession],
        settings: BotSettingsService,
    ) -> None:
        self._gateway = gateway
        self._session_factory = session_factory
        self._settings = settings

    async def check(self, telegram_id: int) -> SubscriptionDecision:
        """Return a fresh Telegram-authoritative subscription decision."""
        settings = await self._settings.get()
        if not settings.subscription_required:
            return SubscriptionDecision(settings=settings, subscribed=True)
        if settings.subscription_channel_id is None:
            logger.error("subscription_channel_not_configured")
            await self._record_result(telegram_id, SubscriptionStatus.VERIFICATION_FAILED)
            return SubscriptionDecision(settings, subscribed=False, verification_failed=True)
        try:
            subscribed = await self._gateway.is_subscribed(
                telegram_id, settings.subscription_channel_id
            )
        except SubscriptionVerificationError:
            logger.warning("subscription_verification_failed")
            await self._record_result(telegram_id, SubscriptionStatus.VERIFICATION_FAILED)
            return SubscriptionDecision(settings, subscribed=False, verification_failed=True)

        status = (
            SubscriptionStatus.SUBSCRIBED
            if subscribed
            else SubscriptionStatus.NOT_SUBSCRIBED
        )
        await self._record_result(telegram_id, status)
        return SubscriptionDecision(settings=settings, subscribed=subscribed)

    async def ensure_subscribed(self, telegram_id: int) -> None:
        """Raise a domain error when fresh verification does not grant access."""
        decision = await self.check(telegram_id)
        if decision.verification_failed:
            raise SubscriptionVerificationError("Telegram could not verify the subscription")
        if not decision.allowed:
            raise UserNotSubscribedError

    async def _record_result(self, telegram_id: int, status: SubscriptionStatus) -> None:
        """Persist subscription state and related events in one short transaction."""
        checked_at = datetime.now(UTC)
        async with session_scope(self._session_factory) as session:
            user = await UserRepository(session).update_subscription(
                telegram_id, status, checked_at
            )
            user_id = user.id if user is not None else None
            await EventRepository(session).create(
                EventType.SUBSCRIPTION_CHECKED,
                user_id=user_id,
                telegram_id=telegram_id,
                metadata={"status": status.value},
            )
            outcome = (
                EventType.SUBSCRIPTION_PASSED
                if status is SubscriptionStatus.SUBSCRIBED
                else EventType.SUBSCRIPTION_FAILED
            )
            await EventRepository(session).create(
                outcome,
                user_id=user_id,
                telegram_id=telegram_id,
                metadata={"status": status.value},
            )
