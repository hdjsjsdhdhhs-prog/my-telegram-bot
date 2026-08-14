"""Database operations for generic business events."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import EventType
from app.models.event import Event
from app.schemas.event import JsonValue


@dataclass(frozen=True, slots=True)
class EventRowsPage:
    """Bounded event page for administrator audit views."""

    items: Sequence[Event]
    page: int
    has_previous: bool
    has_next: bool


class EventRepository:
    """Persist and query immutable analytics events."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        event_type: EventType,
        *,
        user_id: UUID | None = None,
        telegram_id: int | None = None,
        metadata: Mapping[str, JsonValue] | None = None,
    ) -> Event:
        """Persist one generic event."""
        now = datetime.now(UTC)
        event = Event(
            event_type=event_type,
            user_id=user_id,
            telegram_id=telegram_id,
            event_metadata=dict(metadata or {}),
            created_at=now,
            updated_at=now,
        )
        self._session.add(event)
        await self._session.flush()
        return event

    async def for_telegram_user(self, telegram_id: int) -> Sequence[Event]:
        """Return a user's events in chronological order."""
        result = await self._session.execute(
            select(Event)
            .where(Event.telegram_id == telegram_id)
            .order_by(Event.created_at, Event.id)
        )
        return result.scalars().all()

    async def recent_for_user(self, user_id: UUID, limit: int) -> Sequence[Event]:
        """Return a bounded newest-first user activity list."""
        result = await self._session.execute(
            select(Event)
            .where(Event.user_id == user_id)
            .order_by(Event.created_at.desc(), Event.id.desc())
            .limit(limit)
        )
        return result.scalars().all()

    async def admin_log_page(
        self,
        page: int,
        page_size: int,
        event_types: Sequence[EventType],
    ) -> EventRowsPage:
        """Return a bounded audit-log page for selected operational event types."""
        result = await self._session.execute(
            select(Event)
            .where(Event.event_type.in_(event_types))
            .order_by(Event.created_at.desc(), Event.id.desc())
            .offset(page * page_size)
            .limit(page_size + 1)
        )
        rows = list(result.scalars().all())
        return EventRowsPage(
            items=rows[:page_size],
            page=page,
            has_previous=page > 0,
            has_next=len(rows) > page_size,
        )
