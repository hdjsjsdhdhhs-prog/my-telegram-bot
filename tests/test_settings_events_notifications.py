"""Tests for persistent settings, generic events, and first-contact notifications."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.types import BroadcastDeliveryResult
from app.enums import EventType
from app.repositories.events import EventRepository
from app.schemas.broadcast import BroadcastRequest
from app.schemas.settings import BotSettingsUpdate
from app.services.event_service import EventService
from app.services.interaction_service import UserInteractionService
from app.services.notification_service import NotificationService
from app.services.settings_service import BotSettingsService
from app.services.user_service import TelegramUserData, UserService


class RecordingTelegram:
    """Gateway double that captures direct notifications."""

    def __init__(self) -> None:
        self.messages: list[tuple[int, str]] = []

    async def is_subscribed(self, user_id: int, channel_id: int | str) -> bool:
        return True

    async def send_text(self, user_id: int, text: str) -> bool:
        self.messages.append((user_id, text))
        return True

    async def send_broadcast(
        self, user_id: int, request: BroadcastRequest
    ) -> BroadcastDeliveryResult:
        return BroadcastDeliveryResult(delivered=True)

    async def answer_callback(self, callback_id: str, text: str) -> None:
        return None


def environment(**overrides: object) -> Settings:
    """Build valid bootstrap defaults for persistent-setting tests."""
    values: dict[str, object] = {
        "bot_token": "test-token",
        "mini_app_url": "https://store.test",
        "support_url": "https://t.me/support_test",
        "feature_subscription_gate": False,
    }
    values.update(overrides)
    return Settings.model_validate(values)


async def test_settings_defaults_are_initialized_once_and_updated(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Environment values seed once; later reads use the persistent row."""
    service = BotSettingsService(session_factory, environment())

    defaults = await service.get()
    updated = await service.update(
        BotSettingsUpdate(
            information_message="Updated information",
            store_url="https://new-store.test/app",
            new_user_notifications_enabled=False,
        )
    )
    replacement_service = BotSettingsService(
        session_factory, environment(mini_app_url="https://ignored.test")
    )

    assert defaults.store_url == "https://store.test/"
    assert updated.information_message == "Updated information"
    assert updated.new_user_notifications_enabled is False
    assert (await replacement_service.get()).store_url == "https://new-store.test/app"


async def test_settings_toggles_are_service_owned_and_persistent(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """One-click admin policies are executed and persisted by the service."""
    service = BotSettingsService(
        session_factory,
        environment(
            channel_id=-100123,
            channel_url="https://t.me/required_channel",
        ),
    )

    subscription = await service.toggle_subscription_required()
    notifications = await service.toggle_new_user_notifications()

    assert subscription.subscription_required is True
    assert notifications.new_user_notifications_enabled is False
    persisted = await service.get()
    assert persisted.subscription_required is True
    assert persisted.new_user_notifications_enabled is False


def test_admin_setting_drafts_reject_unsafe_urls_and_channels() -> None:
    """Settings validation permits Telegram-compatible destinations only."""
    with pytest.raises(ValueError, match="https"):
        BotSettingsService.validate_store_url("http://store.test")
    with pytest.raises(ValueError):
        BotSettingsService.validate_support_url("javascript:alert(1)")
    with pytest.raises(ValueError, match="Channel ID"):
        BotSettingsService.validate_subscription_channel(
            "not a channel",
            "https://t.me/valid_channel",
        )


async def test_admin_setting_changes_create_a_safe_audit_event(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Important runtime changes identify fields and values without storing secrets."""
    service = BotSettingsService(session_factory, environment())

    updated = await service.update_store_url("https://store.test/new", admin_id=700)

    assert updated.store_url == "https://store.test/new"
    async with session_factory() as session:
        events = await EventRepository(session).for_telegram_user(700)
        assert len(events) == 1
        assert events[0].event_type is EventType.SETTING_CHANGED
        assert events[0].event_metadata["settings"] == ["store_url"]
        assert "bot_token" not in str(events[0].event_metadata)


async def test_event_service_records_mini_app_event(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """The generic service stores extensible event metadata."""
    users = UserService(session_factory)
    user = await users.register(TelegramUserData(90, None, "Mini", None, "en"))

    await EventService(session_factory).record_for_telegram_user(
        EventType.MINI_APP_OPENED,
        user.telegram_id,
        metadata={"source": "telegram_web_app_data"},
    )

    async with session_factory() as session:
        events = await EventRepository(session).for_telegram_user(user.telegram_id)
        assert [event.event_type for event in events] == [
            EventType.USER_REGISTERED,
            EventType.MINI_APP_OPENED,
        ]
        assert events[-1].event_metadata == {"source": "telegram_web_app_data"}


async def test_new_user_notification_is_sent_exactly_once(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Only the atomic insertion winner triggers administrator notification."""
    gateway = RecordingTelegram()
    settings = BotSettingsService(
        session_factory,
        environment(admin_ids=(1001, 1002), new_user_notifications_enabled=True),
    )
    interactions = UserInteractionService(
        UserService(session_factory),
        settings,
        NotificationService(gateway, (1001, 1002)),
    )
    data = TelegramUserData(99, "test_user", "John", "Smith", "en")

    first = await interactions.register(data)
    second = await interactions.register(data)

    assert first.is_new is True
    assert second.is_new is False
    assert [recipient for recipient, _ in gateway.messages] == [1001, 1002]
    assert all("Total users: 1" in text for _, text in gateway.messages)
