"""Server-side administrator authorization tests."""

from typing import cast

from aiogram.types import Message, User

from app.bot.filters.admin import AdminFilter


def telegram_user(telegram_id: int) -> User:
    """Build a minimal valid aiogram user."""
    return User(id=telegram_id, is_bot=False, first_name="Test")


async def test_configured_admin_is_accepted() -> None:
    """Configured IDs pass the server-side authorization filter."""
    event = cast(Message, type("Event", (), {"from_user": telegram_user(10)})())
    assert await AdminFilter((10, 20))(event) is True


async def test_normal_user_is_rejected() -> None:
    """Hiding buttons is not required for rejecting an untrusted callback actor."""
    event = cast(Message, type("Event", (), {"from_user": telegram_user(99)})())
    assert await AdminFilter((10, 20))(event) is False
