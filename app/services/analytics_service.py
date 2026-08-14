"""Analytics application service."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.session import session_scope
from app.repositories.analytics import AnalyticsRepository
from app.schemas.analytics import AnalyticsSnapshot, BroadcastStatistics, UserStatistics

__all__ = ["AnalyticsService", "AnalyticsSnapshot", "BroadcastStatistics", "UserStatistics"]


class AnalyticsService:
    """Expose operational analytics through short read transactions."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def summary(self) -> AnalyticsSnapshot:
        """Return headline operational statistics."""
        async with session_scope(self._session_factory) as session:
            return await AnalyticsRepository(session).summary()

    async def user_statistics(self) -> UserStatistics:
        """Return detailed user and subscription aggregates."""
        async with session_scope(self._session_factory) as session:
            return await AnalyticsRepository(session).user_statistics()

    async def broadcast_statistics(self) -> BroadcastStatistics:
        """Return aggregate broadcast delivery statistics."""
        async with session_scope(self._session_factory) as session:
            return await AnalyticsRepository(session).broadcast_statistics()
