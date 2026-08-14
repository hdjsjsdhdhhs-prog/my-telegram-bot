"""Unit tests for framework-independent user services."""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.enums import EventType
from app.repositories.events import EventRepository
from app.repositories.users import UserRepository
from app.services.user_service import TelegramUserData, UserService


async def test_user_service_atomically_upserts_user(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Concurrent registration keeps one normalized user row."""
    service = UserService(session_factory)
    first = TelegramUserData(42, "first", "First", None, "ru")
    second = TelegramUserData(42, "latest", "Latest", None, "ru")

    results = await asyncio.gather(service.register(first), service.register(second))

    assert sum(result.is_new for result in results) == 1
    async with session_factory() as session:
        assert await UserRepository(session).active_telegram_ids() == [42]
        events = await EventRepository(session).for_telegram_user(42)
        assert [event.event_type for event in events] == [EventType.USER_REGISTERED]


async def test_existing_user_profile_and_activity_are_updated(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """A returning user refreshes mutable Telegram profile data."""
    service = UserService(session_factory)
    first = await service.register(TelegramUserData(7, "old", "Old", None, "en"))
    second = await service.register(
        TelegramUserData(7, "new", "New", "Name", "ru", is_bot=True)
    )

    assert first.is_new is True
    assert second.is_new is False
    async with session_factory() as session:
        user = await UserRepository(session).get_by_telegram_id(7)
        assert user is not None
        assert user.username == "new"
        assert user.first_name == "New"
        assert user.last_name == "Name"
        assert user.language_code == "ru"
        assert user.is_bot is True
        assert user.last_activity_at >= first.registered_at


async def test_start_counter_timestamps_and_events_are_recorded(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Every start increments atomically and produces a generic event."""
    service = UserService(session_factory)
    await service.register(TelegramUserData(8, None, "User", None, "en"))

    await asyncio.gather(service.record_start(8), service.record_start(8))

    async with session_factory() as session:
        user = await UserRepository(session).get_by_telegram_id(8)
        assert user is not None
        assert user.start_count == 2
        assert user.last_start_at is not None
        assert user.last_activity_at == user.last_start_at
        events = await EventRepository(session).for_telegram_user(8)
        assert [event.event_type for event in events].count(EventType.START) == 2
