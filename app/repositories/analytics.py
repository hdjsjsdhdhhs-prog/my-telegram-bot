"""Read-only SQL aggregate queries for operational analytics."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import SubscriptionStatus
from app.models.broadcast import Broadcast, BroadcastRecipient, BroadcastStatus
from app.models.user import User
from app.schemas.analytics import AnalyticsSnapshot, BroadcastStatistics, UserStatistics


class AnalyticsRepository:
    """Efficient aggregate reads used by the existing analytics service."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def summary(self) -> AnalyticsSnapshot:
        """Fetch compact dashboard metrics without loading domain rows."""
        user_row = (
            await self._session.execute(
                select(
                    func.count(User.id),
                    func.sum(case((User.is_active.is_(True), 1), else_=0)),
                    func.sum(case((User.is_blocked.is_(True), 1), else_=0)),
                ).where(User.deleted_at.is_(None))
            )
        ).one()
        broadcast_row = (
            await self._session.execute(
                select(func.count(Broadcast.id), func.coalesce(func.sum(Broadcast.sent_count), 0))
            )
        ).one()
        return AnalyticsSnapshot(
            total_users=int(user_row[0] or 0),
            active_users=int(user_row[1] or 0),
            blocked_users=int(user_row[2] or 0),
            broadcasts=int(broadcast_row[0] or 0),
            sent_messages=int(broadcast_row[1] or 0),
        )

    async def user_statistics(self, now: datetime | None = None) -> UserStatistics:
        """Calculate user lifecycle statistics in one SQL aggregate query."""
        current = now or datetime.now(UTC)
        today = current.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday = today - timedelta(days=1)
        week = today - timedelta(days=today.weekday())
        month = today.replace(day=1)
        row = (
            await self._session.execute(
                select(
                    func.count(User.id),
                    func.sum(case((User.registered_at >= today, 1), else_=0)),
                    func.sum(
                        case(
                            (
                                (User.registered_at >= yesterday)
                                & (User.registered_at < today),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    func.sum(case((User.registered_at >= week, 1), else_=0)),
                    func.sum(case((User.registered_at >= month, 1), else_=0)),
                    func.sum(case((User.last_activity_at >= today, 1), else_=0)),
                    func.sum(case((User.last_activity_at >= week, 1), else_=0)),
                    func.coalesce(func.sum(User.start_count), 0),
                    func.coalesce(func.avg(User.start_count), 0.0),
                    func.sum(
                        case(
                            (User.subscription_status == SubscriptionStatus.SUBSCRIBED, 1),
                            else_=0,
                        )
                    ),
                    func.sum(case((User.is_blocked.is_(True), 1), else_=0)),
                ).where(User.deleted_at.is_(None))
            )
        ).one()
        return UserStatistics(
            total_users=int(row[0] or 0),
            new_today=int(row[1] or 0),
            new_yesterday=int(row[2] or 0),
            new_this_week=int(row[3] or 0),
            new_this_month=int(row[4] or 0),
            active_today=int(row[5] or 0),
            active_this_week=int(row[6] or 0),
            total_starts=int(row[7] or 0),
            average_starts=float(row[8] or 0.0),
            subscribed_users=int(row[9] or 0),
            blocked_users=int(row[10] or 0),
        )

    async def broadcast_statistics(self) -> BroadcastStatistics:
        """Calculate aggregate delivery statistics in one SQL query."""
        row = (
            await self._session.execute(
                select(
                    func.count(Broadcast.id),
                    func.sum(case((Broadcast.status == BroadcastStatus.COMPLETED, 1), else_=0)),
                    func.sum(case((Broadcast.status == BroadcastStatus.RUNNING, 1), else_=0)),
                    func.sum(case((Broadcast.status == BroadcastStatus.FAILED, 1), else_=0)),
                    func.sum(case((Broadcast.status == BroadcastStatus.CANCELLED, 1), else_=0)),
                    func.coalesce(func.sum(Broadcast.sent_count), 0),
                    func.coalesce(func.sum(Broadcast.failed_count), 0),
                    func.coalesce(func.sum(Broadcast.blocked_count), 0),
                )
            )
        ).one()
        attempted = int(
            await self._session.scalar(
                select(func.coalesce(func.sum(BroadcastRecipient.attempts), 0))
            )
            or 0
        )
        successful = int(row[5] or 0)
        failed = int(row[6] or 0)
        completed_recipients = successful + failed
        return BroadcastStatistics(
            total_broadcasts=int(row[0] or 0),
            completed=int(row[1] or 0),
            running=int(row[2] or 0),
            failed=int(row[3] or 0),
            cancelled=int(row[4] or 0),
            attempted_messages=attempted,
            successful_deliveries=successful,
            failed_deliveries=failed,
            blocked_users=int(row[7] or 0),
            average_success_rate=(
                successful / completed_recipients * 100
                if completed_recipients
                else 0.0
            ),
        )
