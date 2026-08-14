"""Mandatory-subscription policy and Telegram membership tests."""

import pytest
from aiogram.enums import ChatMemberStatus
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.bot.gateways import membership_grants_access
from app.core.config import Settings
from app.core.exceptions import SubscriptionVerificationError
from app.core.types import BroadcastDeliveryResult
from app.enums import EventType, SubscriptionStatus
from app.repositories.events import EventRepository
from app.repositories.users import UserRepository
from app.schemas.broadcast import BroadcastRequest
from app.services.settings_service import BotSettingsService
from app.services.subscription_service import SubscriptionService
from app.services.user_service import TelegramUserData, UserService


class SubscriptionTelegram:
    """Gateway double for live subscription decisions."""

    def __init__(self, subscribed: bool = True, *, fail: bool = False) -> None:
        self.subscribed = subscribed
        self.fail = fail
        self.checks = 0

    async def is_subscribed(self, user_id: int, channel_id: int | str) -> bool:
        self.checks += 1
        if self.fail:
            raise SubscriptionVerificationError("API unavailable")
        return self.subscribed

    async def send_text(self, user_id: int, text: str) -> bool:
        return True

    async def send_broadcast(
        self, user_id: int, request: BroadcastRequest
    ) -> BroadcastDeliveryResult:
        return BroadcastDeliveryResult(delivered=True)

    async def answer_callback(self, callback_id: str, text: str) -> None:
        return None


def subscription_environment(*, required: bool = True) -> Settings:
    """Return valid persistent defaults for subscription tests."""
    return Settings(
        bot_token="test-token",
        mini_app_url="https://store.test",
        feature_subscription_gate=required,
        channel_id=-100123,
        channel_url="https://t.me/required_channel",
    )


async def build_service(
    session_factory: async_sessionmaker[AsyncSession],
    gateway: SubscriptionTelegram,
    *,
    required: bool = True,
) -> SubscriptionService:
    """Register the user and compose a subscription service."""
    await UserService(session_factory).register(TelegramUserData(42, None, "User", None, "en"))
    settings = BotSettingsService(
        session_factory, subscription_environment(required=required)
    )
    return SubscriptionService(gateway, session_factory, settings)


@pytest.mark.parametrize(
    ("status", "is_member", "accepted"),
    [
        (ChatMemberStatus.MEMBER, False, True),
        (ChatMemberStatus.ADMINISTRATOR, False, True),
        (ChatMemberStatus.CREATOR, False, True),
        (ChatMemberStatus.RESTRICTED, True, True),
        (ChatMemberStatus.RESTRICTED, False, False),
        (ChatMemberStatus.LEFT, False, False),
        (ChatMemberStatus.KICKED, False, False),
    ],
)
def test_telegram_membership_semantics(
    status: ChatMemberStatus, is_member: bool, accepted: bool
) -> None:
    """Only current members pass, including restricted current members."""
    assert membership_grants_access(status, is_member=is_member) is accepted


@pytest.mark.parametrize(
    ("subscribed", "stored_status"),
    [(True, "subscribed"), (False, "not_subscribed")],
)
async def test_live_subscription_result_is_persisted_and_tracked(
    session_factory: async_sessionmaker[AsyncSession],
    subscribed: bool,
    stored_status: str,
) -> None:
    """Telegram remains authoritative while the database stores analytics state."""
    gateway = SubscriptionTelegram(subscribed)
    service = await build_service(session_factory, gateway)

    decision = await service.check(42)

    assert decision.allowed is subscribed
    assert gateway.checks == 1
    async with session_factory() as session:
        user = await UserRepository(session).get_by_telegram_id(42)
        assert user is not None
        assert user.subscription_status.value == stored_status
        assert user.subscription_checked_at is not None
        events = await EventRepository(session).for_telegram_user(42)
        assert EventType.SUBSCRIPTION_CHECKED in [event.event_type for event in events]
        expected = (
            EventType.SUBSCRIPTION_PASSED if subscribed else EventType.SUBSCRIPTION_FAILED
        )
        assert expected in [event.event_type for event in events]


async def test_subscription_api_error_never_grants_access(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """An unverifiable membership is explicit and fail-closed."""
    service = await build_service(session_factory, SubscriptionTelegram(fail=True))

    decision = await service.check(42)

    assert decision.allowed is False
    assert decision.verification_failed is True
    async with session_factory() as session:
        user = await UserRepository(session).get_by_telegram_id(42)
        assert user is not None
        assert user.subscription_status is SubscriptionStatus.VERIFICATION_FAILED


async def test_disabled_subscription_gate_skips_telegram(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """A disabled gate grants access without an unnecessary API request."""
    gateway = SubscriptionTelegram(False)
    service = await build_service(session_factory, gateway, required=False)

    decision = await service.check(42)

    assert decision.allowed is True
    assert gateway.checks == 0
