"""Dependency container assembled at the application boundary."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.types import TelegramGateway
from app.services.analytics_service import AnalyticsService
from app.services.broadcast_composer_service import BroadcastComposerService
from app.services.broadcast_service import BroadcastService
from app.services.event_service import EventService
from app.services.interaction_service import UserInteractionService
from app.services.notification_service import NotificationService
from app.services.settings_service import BotSettingsService
from app.services.start_service import StartService
from app.services.subscription_service import SubscriptionService
from app.services.user_service import UserService


@dataclass(frozen=True, slots=True)
class ApplicationServices:
    """Long-lived application services injected into Telegram handlers."""

    settings: Settings
    users: UserService
    interactions: UserInteractionService
    bot_settings: BotSettingsService
    events: EventService
    notifications: NotificationService
    starts: StartService
    subscriptions: SubscriptionService
    analytics: AnalyticsService
    broadcasts: BroadcastService
    broadcast_composer: BroadcastComposerService

    @classmethod
    def build(
        cls,
        session_factory: async_sessionmaker[AsyncSession],
        telegram: TelegramGateway,
        settings: Settings,
    ) -> "ApplicationServices":
        """Compose services from infrastructure dependencies."""
        users = UserService(session_factory)
        bot_settings = BotSettingsService(session_factory, settings)
        events = EventService(session_factory)
        notifications = NotificationService(telegram, settings.admin_ids)
        interactions = UserInteractionService(users, bot_settings, notifications)
        subscriptions = SubscriptionService(telegram, session_factory, bot_settings)
        return cls(
            settings=settings,
            users=users,
            interactions=interactions,
            bot_settings=bot_settings,
            events=events,
            notifications=notifications,
            starts=StartService(users, subscriptions),
            subscriptions=subscriptions,
            analytics=AnalyticsService(session_factory),
            broadcasts=BroadcastService(session_factory, telegram, settings),
            broadcast_composer=BroadcastComposerService(),
        )
