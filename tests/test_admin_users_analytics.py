"""Administrator user-management and SQL analytics tests."""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.enums import EventType, SubscriptionStatus
from app.repositories.events import EventRepository
from app.repositories.users import UserRepository
from app.services.analytics_service import AnalyticsService
from app.services.user_service import TelegramUserData, UserService


async def _register_users(users: UserService, count: int) -> None:
    for telegram_id in range(1, count + 1):
        await users.register(
            TelegramUserData(
                telegram_id=telegram_id,
                username=f"user_{telegram_id}",
                first_name=f"Name{telegram_id}",
                last_name=None,
                language_code="en",
            )
        )


async def test_user_pages_are_bounded_and_stably_ordered(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Admin pages fetch only one bounded page plus the next-page sentinel."""
    users = UserService(session_factory)
    await _register_users(users, 10)

    first = await users.list_users(0)
    second = await users.list_users(1)

    assert len(first.items) == 8
    assert first.has_previous is False
    assert first.has_next is True
    assert [item.telegram_id for item in second.items] == [2, 1]
    assert second.has_previous is True
    assert second.has_next is False


async def test_user_search_supports_id_username_and_name_prefix(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Search stays database-backed and records a non-sensitive admin audit event."""
    users = UserService(session_factory)
    await users.register(TelegramUserData(12345, "john_admin", "John", None, "en"))

    by_id = await users.search_users("12345", 0, admin_id=900)
    by_username = await users.search_users("@john", 0, admin_id=900)
    by_name = await users.search_users("Joh", 0, admin_id=900)

    assert [item.telegram_id for item in by_id.items] == [12345]
    assert [item.telegram_id for item in by_username.items] == [12345]
    assert [item.telegram_id for item in by_name.items] == [12345]
    async with session_factory() as session:
        events = await EventRepository(session).for_telegram_user(900)
        assert [event.event_type for event in events] == [
            EventType.USER_SEARCHED,
            EventType.USER_SEARCHED,
            EventType.USER_SEARCHED,
        ]
        assert all("query" not in event.event_metadata for event in events)


async def test_user_profile_exposes_blocked_and_subscription_state(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """The profile reflects persisted delivery and subscription observations."""
    users = UserService(session_factory)
    registered = await users.register(
        TelegramUserData(55, "blocked_user", "Blocked", None, "en")
    )
    async with session_factory() as session:
        repository = UserRepository(session)
        await repository.update_subscription(
            55,
            SubscriptionStatus.SUBSCRIBED,
            datetime.now(UTC),
        )
        await repository.mark_inactive(55, blocked=True)
        await session.commit()

    profile = await users.profile(registered.user_id)

    assert profile is not None
    assert profile.subscription_status is SubscriptionStatus.SUBSCRIBED
    assert profile.is_blocked is True
    assert profile.is_active is False


async def test_user_statistics_use_persisted_aggregates(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Lifecycle and subscription statistics are calculated by the repository query."""
    users = UserService(session_factory)
    await _register_users(users, 3)
    await users.record_start(1)
    await users.record_start(1)
    await users.record_start(2)
    async with session_factory() as session:
        repository = UserRepository(session)
        await repository.update_subscription(
            1,
            SubscriptionStatus.SUBSCRIBED,
            datetime.now(UTC),
        )
        await repository.mark_inactive(3, blocked=True)
        await session.commit()

    statistics = await AnalyticsService(session_factory).user_statistics()

    assert statistics.total_users == 3
    assert statistics.new_today == 3
    assert statistics.active_today == 3
    assert statistics.total_starts == 3
    assert statistics.average_starts == 1.0
    assert statistics.subscribed_users == 1
    assert statistics.blocked_users == 1
