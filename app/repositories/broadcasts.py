"""Repository for the existing durable broadcast jobs and recipients."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.broadcast import Broadcast, BroadcastRecipient, BroadcastStatus
from app.schemas.broadcast import BroadcastRequest


@dataclass(frozen=True, slots=True)
class BroadcastRowsPage:
    """Bounded newest-first broadcast history page."""

    items: Sequence[Broadcast]
    page: int
    has_previous: bool
    has_next: bool


class BroadcastRepository:
    """Database operations for the single durable broadcast subsystem."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        admin_id: int,
        request: BroadcastRequest,
        recipient_ids: Sequence[int],
    ) -> Broadcast:
        """Create a confirmed broadcast and recipient snapshot atomically."""
        broadcast = Broadcast(
            admin_telegram_id=admin_id,
            content_type=request.content_type,
            message_text=request.text or "",
            file_id=request.file_id,
            parse_mode=request.parse_mode,
            buttons=[
                [button.model_dump(mode="json") for button in row]
                for row in request.buttons
            ],
            total_count=len(recipient_ids),
            status=BroadcastStatus.PENDING,
        )
        self._session.add(broadcast)
        await self._session.flush()
        self._session.add_all(
            [
                BroadcastRecipient(broadcast_id=broadcast.id, telegram_id=telegram_id)
                for telegram_id in recipient_ids
            ]
        )
        await self._session.flush()
        return broadcast

    async def mark_running(self, broadcast_id: UUID) -> bool:
        """Transition a pending job once while preserving recovery timestamps."""
        now = datetime.now(UTC)
        result = await self._session.execute(
            update(Broadcast)
            .where(
                Broadcast.id == broadcast_id,
                Broadcast.status == BroadcastStatus.PENDING,
            )
            .values(
                status=BroadcastStatus.RUNNING,
                started_at=now,
                updated_at=now,
            )
            .returning(Broadcast.id)
        )
        return result.scalar_one_or_none() is not None

    async def get(self, broadcast_id: UUID) -> Broadcast | None:
        """Load a broadcast job by identifier."""
        return await self._session.get(Broadcast, broadcast_id)

    async def history_page(self, page: int, page_size: int) -> BroadcastRowsPage:
        """Return a bounded stable broadcast history page."""
        result = await self._session.execute(
            select(Broadcast)
            .order_by(Broadcast.created_at.desc(), Broadcast.id.desc())
            .offset(page * page_size)
            .limit(page_size + 1)
        )
        rows = list(result.scalars().all())
        return BroadcastRowsPage(
            items=rows[:page_size],
            page=page,
            has_previous=page > 0,
            has_next=len(rows) > page_size,
        )

    async def total_attempts(self, broadcast_id: UUID) -> int:
        """Return the persisted number of recipient delivery attempts."""
        value = await self._session.scalar(
            select(func.coalesce(func.sum(BroadcastRecipient.attempts), 0)).where(
                BroadcastRecipient.broadcast_id == broadcast_id
            )
        )
        return int(value or 0)

    async def delivery_progress(
        self, broadcast_id: UUID, retry_limit: int
    ) -> tuple[int, int, int, int, int]:
        """Return live recipient counters without scanning rows in Python."""
        failed_condition = BroadcastRecipient.permanent_failure.is_(True) | (
            BroadcastRecipient.attempts >= retry_limit
        )
        row = (
            await self._session.execute(
                select(
                    func.count(BroadcastRecipient.id),
                    func.sum(case((BroadcastRecipient.sent.is_(True), 1), else_=0)),
                    func.sum(case((failed_condition, 1), else_=0)),
                    func.sum(case((BroadcastRecipient.blocked.is_(True), 1), else_=0)),
                    func.coalesce(func.sum(BroadcastRecipient.attempts), 0),
                ).where(BroadcastRecipient.broadcast_id == broadcast_id)
            )
        ).one()
        return (
            int(row[0] or 0),
            int(row[1] or 0),
            int(row[2] or 0),
            int(row[3] or 0),
            int(row[4] or 0),
        )

    async def pending_recipients(
        self, broadcast_id: UUID, limit: int, retry_limit: int
    ) -> Sequence[BroadcastRecipient]:
        """Fetch a bounded batch still eligible for delivery."""
        result = await self._session.execute(
            select(BroadcastRecipient)
            .where(
                BroadcastRecipient.broadcast_id == broadcast_id,
                BroadcastRecipient.sent.is_(False),
                BroadcastRecipient.permanent_failure.is_(False),
                BroadcastRecipient.attempts < retry_limit,
            )
            .order_by(BroadcastRecipient.telegram_id)
            .limit(limit)
        )
        return result.scalars().all()

    async def unfinished_ids(self) -> Sequence[UUID]:
        """Return jobs interrupted or not yet started."""
        result = await self._session.execute(
            select(Broadcast.id)
            .where(Broadcast.status.in_([BroadcastStatus.PENDING, BroadcastStatus.RUNNING]))
            .order_by(Broadcast.created_at, Broadcast.id)
        )
        return result.scalars().all()

    async def mark_recipient(
        self,
        recipient_id: UUID,
        *,
        sent: bool,
        error: str | None = None,
        permanent_failure: bool = False,
        blocked: bool = False,
    ) -> None:
        """Record one classified delivery attempt."""
        await self._session.execute(
            update(BroadcastRecipient)
            .where(BroadcastRecipient.id == recipient_id)
            .values(
                sent=sent,
                attempts=BroadcastRecipient.attempts + 1,
                permanent_failure=permanent_failure,
                blocked=blocked,
                last_error=error,
                updated_at=datetime.now(UTC),
            )
        )

    async def finish(self, broadcast_id: UUID, status: BroadcastStatus) -> None:
        """Update accurate aggregate counters and final status."""
        row = (
            await self._session.execute(
                select(
                    func.count(BroadcastRecipient.id),
                    func.sum(case((BroadcastRecipient.sent.is_(True), 1), else_=0)),
                    func.sum(case((BroadcastRecipient.blocked.is_(True), 1), else_=0)),
                ).where(BroadcastRecipient.broadcast_id == broadcast_id)
            )
        ).one()
        total = int(row[0] or 0)
        sent = int(row[1] or 0)
        blocked = int(row[2] or 0)
        failed = total - sent
        now = datetime.now(UTC)
        await self._session.execute(
            update(Broadcast)
            .where(Broadcast.id == broadcast_id)
            .values(
                status=status,
                sent_count=sent,
                failed_count=failed,
                blocked_count=blocked,
                other_failed_count=max(0, failed - blocked),
                completed_at=now,
                updated_at=now,
            )
        )

    async def cancel(self, broadcast_id: UUID) -> bool:
        """Cancel a queued broadcast before delivery begins."""
        now = datetime.now(UTC)
        result = await self._session.execute(
            update(Broadcast)
            .where(
                Broadcast.id == broadcast_id,
                Broadcast.status == BroadcastStatus.PENDING,
            )
            .values(
                status=BroadcastStatus.CANCELLED,
                completed_at=now,
                updated_at=now,
            )
            .returning(Broadcast.id)
        )
        return result.scalar_one_or_none() is not None

    async def result(self, broadcast_id: UUID) -> tuple[int, int, int, int, int] | None:
        """Return persisted aggregate counters for a broadcast."""
        row = await self._session.execute(
            select(
                Broadcast.total_count,
                Broadcast.sent_count,
                Broadcast.failed_count,
                Broadcast.blocked_count,
                Broadcast.other_failed_count,
            ).where(Broadcast.id == broadcast_id)
        )
        result = row.one_or_none()
        if result is None:
            return None
        return (
            int(result[0]),
            int(result[1]),
            int(result[2]),
            int(result[3]),
            int(result[4]),
        )
