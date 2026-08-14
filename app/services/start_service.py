"""Business orchestration for the /start use case."""

from dataclasses import dataclass

from app.schemas.settings import BotSettingsData
from app.services.subscription_service import SubscriptionDecision, SubscriptionService
from app.services.user_service import UserService


@dataclass(frozen=True, slots=True)
class StartResult:
    """Access decision and runtime content required by the transport layer."""

    settings: BotSettingsData
    subscription: SubscriptionDecision


class StartService:
    """Record a start and resolve current mandatory-subscription access."""

    def __init__(self, users: UserService, subscriptions: SubscriptionService) -> None:
        self._users = users
        self._subscriptions = subscriptions

    async def execute(self, telegram_id: int) -> StartResult:
        """Run the complete /start business flow outside the handler."""
        await self._users.record_start(telegram_id)
        subscription = await self._subscriptions.check(telegram_id)
        return StartResult(settings=subscription.settings, subscription=subscription)
