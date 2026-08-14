"""Application service for generic event tracking."""

from collections.abc import Mapping
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.session import session_scope
from app.enums import EventType
from app.repositories.events import EventRepository
from app.repositories.users import UserRepository
from app.schemas.event import AdminLogItem, AdminLogPage, JsonValue

ADMIN_LOG_PAGE_SIZE = 10
ADMIN_LOG_EVENT_TYPES = (
    EventType.ADMIN_OPENED,
    EventType.SETTING_CHANGED,
    EventType.BROADCAST_CREATED,
    EventType.BROADCAST_STARTED,
    EventType.BROADCAST_COMPLETED,
    EventType.BROADCAST_CANCELLED,
    EventType.USER_SEARCHED,
)


class EventService:
    """Record analytics events independently from Telegram handlers."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def record(
        self,
        event_type: EventType,
        *,
        user_id: UUID | None = None,
        telegram_id: int | None = None,
        metadata: Mapping[str, JsonValue] | None = None,
    ) -> None:
        """Persist one event in a short transaction."""
        async with session_scope(self._session_factory) as session:
            await EventRepository(session).create(
                event_type,
                user_id=user_id,
                telegram_id=telegram_id,
                metadata=metadata,
            )

    async def record_for_telegram_user(
        self,
        event_type: EventType,
        telegram_id: int,
        *,
        metadata: Mapping[str, JsonValue] | None = None,
    ) -> None:
        """Resolve the internal user ID and persist a user-scoped event."""
        async with session_scope(self._session_factory) as session:
            user = await UserRepository(session).get_by_telegram_id(telegram_id)
            await EventRepository(session).create(
                event_type,
                user_id=user.id if user is not None else None,
                telegram_id=telegram_id,
                metadata=metadata,
            )

    async def admin_logs(self, page: int) -> AdminLogPage:
        """Return a bounded newest-first operational audit log."""
        normalized_page = max(0, page)
        async with session_scope(self._session_factory) as session:
            result = await EventRepository(session).admin_log_page(
                normalized_page,
                ADMIN_LOG_PAGE_SIZE,
                ADMIN_LOG_EVENT_TYPES,
            )
            return AdminLogPage(
                items=tuple(
                    AdminLogItem(
                        event_type=event.event_type,
                        telegram_id=event.telegram_id,
                        metadata=event.event_metadata,
                        created_at=event.created_at,
                    )
                    for event in result.items
                ),
                page=result.page,
                has_previous=result.has_previous,
                has_next=result.has_next,
            )
