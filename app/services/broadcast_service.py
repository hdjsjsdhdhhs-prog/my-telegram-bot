"""Broadcast orchestration with short, explicit database transactions."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.exceptions import BroadcastError
from app.core.types import BroadcastDeliveryResult, TelegramGateway
from app.database.session import session_scope
from app.enums import DeliveryFailureKind, EventType
from app.models.broadcast import Broadcast, BroadcastStatus
from app.repositories.broadcasts import BroadcastRepository
from app.repositories.events import EventRepository
from app.repositories.users import UserRepository
from app.schemas.broadcast import (
    BroadcastAudience,
    BroadcastButton,
    BroadcastDetails,
    BroadcastListItem,
    BroadcastPage,
    BroadcastProgress,
    BroadcastRequest,
    BroadcastResult,
)

logger = structlog.get_logger(__name__)
BROADCAST_HISTORY_PAGE_SIZE = 8


@dataclass(frozen=True, slots=True)
class DeliveryAttempt:
    """Result of one Telegram network delivery attempt."""

    recipient_id: UUID
    telegram_id: int
    outcome: BroadcastDeliveryResult


class BroadcastService:
    """Create and deliver durable jobs through the existing recipient snapshots."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        telegram: TelegramGateway,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._telegram = telegram
        self._settings = settings

    async def create(self, admin_id: int, request: BroadcastRequest) -> UUID:
        """Persist a confirmed composition and stable active-user snapshot."""
        async with session_scope(self._session_factory) as session:
            recipient_ids = await UserRepository(session).active_telegram_ids()
            if not recipient_ids:
                raise BroadcastError("There are no active recipients for this broadcast.")
            broadcast = await BroadcastRepository(session).create(
                admin_id, request, recipient_ids
            )
            await EventRepository(session).create(
                EventType.BROADCAST_CREATED,
                telegram_id=admin_id,
                metadata={
                    "broadcast_id": str(broadcast.id),
                    "content_type": request.content_type.value,
                },
            )
            return broadcast.id

    async def audience(self) -> BroadcastAudience:
        """Return the current eligible audience for pre-send confirmation."""
        async with session_scope(self._session_factory) as session:
            recipient_count = await UserRepository(session).active_count()
        return BroadcastAudience(
            recipient_count=recipient_count,
            is_large=(
                recipient_count
                >= self._settings.broadcast_large_audience_warning_threshold
            ),
        )

    async def deliver(self, broadcast_id: UUID) -> BroadcastResult:
        """Deliver one job to completion outside worker-shutdown orchestration."""
        result = await self._deliver(broadcast_id, stop_requested=lambda: False)
        if result is None:  # pragma: no cover - the callback above never stops.
            raise RuntimeError("Uninterruptible broadcast delivery stopped unexpectedly")
        return result

    async def _deliver(
        self,
        broadcast_id: UUID,
        *,
        stop_requested: Callable[[], bool],
    ) -> BroadcastResult | None:
        """Deliver with durable progress and cooperative shutdown between recipients."""
        if stop_requested():
            return None
        async with session_scope(self._session_factory) as session:
            repository = BroadcastRepository(session)
            broadcast = await repository.get(broadcast_id)
            if broadcast is None:
                raise BroadcastError("Broadcast not found.")
            if broadcast.status in {
                BroadcastStatus.COMPLETED,
                BroadcastStatus.CANCELLED,
                BroadcastStatus.FAILED,
            }:
                return self._result_from_broadcast(broadcast)
            request = self._request_from_broadcast(broadcast)
            admin_id = broadcast.admin_telegram_id
            if await repository.mark_running(broadcast_id):
                await EventRepository(session).create(
                    EventType.BROADCAST_STARTED,
                    telegram_id=admin_id,
                    metadata={"broadcast_id": str(broadcast_id)},
                )

        retry_limit = self._settings.broadcast_retry_limit + 1
        while True:
            if stop_requested():
                return None
            async with session_scope(self._session_factory) as session:
                recipients = await BroadcastRepository(session).pending_recipients(
                    broadcast_id,
                    self._settings.broadcast_batch_size,
                    retry_limit,
                )
            if not recipients:
                break
            for recipient in recipients:
                if stop_requested():
                    return None
                try:
                    outcome = await self._telegram.send_broadcast(
                        recipient.telegram_id, request
                    )
                except Exception as exc:
                    logger.exception(
                        "unexpected_broadcast_delivery_error",
                        broadcast_id=str(broadcast_id),
                    )
                    outcome = BroadcastDeliveryResult(
                        False,
                        DeliveryFailureKind.TEMPORARY,
                        str(exc)[:1000],
                    )
                await self._record_attempt(
                    DeliveryAttempt(recipient.id, recipient.telegram_id, outcome)
                )
                if self._settings.broadcast_delay_seconds:
                    await asyncio.sleep(self._settings.broadcast_delay_seconds)

        if stop_requested():
            return None
        async with session_scope(self._session_factory) as session:
            repository = BroadcastRepository(session)
            await repository.finish(broadcast_id, BroadcastStatus.COMPLETED)
            counters = await repository.result(broadcast_id)
            if counters is None:
                raise BroadcastError("Broadcast disappeared during delivery.")
            total_count, sent_count, failed_count, blocked_count, other_failed_count = (
                counters
            )
            await EventRepository(session).create(
                EventType.BROADCAST_COMPLETED,
                telegram_id=admin_id,
                metadata={
                    "broadcast_id": str(broadcast_id),
                    "total_count": total_count,
                    "sent_count": sent_count,
                    "failed_count": failed_count,
                    "blocked_count": blocked_count,
                },
            )
        result = BroadcastResult(
            broadcast_id=str(broadcast_id),
            total_count=total_count,
            sent_count=sent_count,
            failed_count=failed_count,
            blocked_count=blocked_count,
            other_failed_count=other_failed_count,
        )
        await self._notify_completion(admin_id, result)
        return result

    async def recover_incomplete(
        self,
        stop_requested: Callable[[], bool] | None = None,
    ) -> list[BroadcastResult]:
        """Resume durable jobs left pending or running after a process restart."""
        should_stop = stop_requested or (lambda: False)
        async with session_scope(self._session_factory) as session:
            broadcast_ids = await BroadcastRepository(session).unfinished_ids()
        results: list[BroadcastResult] = []
        for broadcast_id in broadcast_ids:
            if should_stop():
                break
            result = await self._deliver(broadcast_id, stop_requested=should_stop)
            if result is None:
                break
            results.append(result)
        return results

    async def preview(
        self, admin_id: int, request: BroadcastRequest
    ) -> BroadcastDeliveryResult:
        """Send a validated composition only to its administrator for preview."""
        try:
            return await self._telegram.send_broadcast(admin_id, request)
        except Exception as exc:
            logger.exception("broadcast_preview_failed")
            return BroadcastDeliveryResult(
                delivered=False,
                failure_kind=DeliveryFailureKind.TEMPORARY,
                error=str(exc)[:1000],
            )

    async def _record_attempt(self, attempt: DeliveryAttempt) -> None:
        """Persist one Telegram outcome immediately to minimize replay after a crash."""
        kind = attempt.outcome.failure_kind
        is_blocked = kind is DeliveryFailureKind.BLOCKED
        permanent = is_blocked or kind is DeliveryFailureKind.PERMANENT
        async with session_scope(self._session_factory) as session:
            await BroadcastRepository(session).mark_recipient(
                attempt.recipient_id,
                sent=attempt.outcome.delivered,
                error=attempt.outcome.error,
                permanent_failure=permanent,
                blocked=is_blocked,
            )
            if permanent:
                await UserRepository(session).mark_inactive(
                    attempt.telegram_id,
                    blocked=is_blocked,
                )

    async def history(self, page: int) -> BroadcastPage:
        """Return one bounded newest-first history page."""
        normalized_page = max(0, page)
        async with session_scope(self._session_factory) as session:
            result = await BroadcastRepository(session).history_page(
                normalized_page, BROADCAST_HISTORY_PAGE_SIZE
            )
            return BroadcastPage(
                items=tuple(self._list_item(item) for item in result.items),
                page=result.page,
                has_previous=result.has_previous,
                has_next=result.has_next,
            )

    async def details(self, broadcast_id: UUID) -> BroadcastDetails | None:
        """Return persisted composition and delivery details."""
        async with session_scope(self._session_factory) as session:
            repository = BroadcastRepository(session)
            broadcast = await repository.get(broadcast_id)
            if broadcast is None:
                return None
            request = self._request_from_broadcast(broadcast)
            return BroadcastDetails(
                **self._list_item(broadcast).model_dump(),
                started_at=broadcast.started_at,
                blocked_count=broadcast.blocked_count,
                other_failed_count=broadcast.other_failed_count,
                attempts=await repository.total_attempts(broadcast_id),
                text=request.text or "",
                file_id=request.file_id,
                buttons=request.buttons,
            )

    async def progress(self, broadcast_id: UUID) -> BroadcastProgress | None:
        """Return live persisted counters without polling Telegram."""
        async with session_scope(self._session_factory) as session:
            repository = BroadcastRepository(session)
            broadcast = await repository.get(broadcast_id)
            if broadcast is None:
                return None
            total, sent, failed, _blocked, _attempts = await repository.delivery_progress(
                broadcast_id, self._settings.broadcast_retry_limit + 1
            )
            processed = sent + failed
            return BroadcastProgress(
                broadcast_id=broadcast.id,
                status=broadcast.status,
                total_count=total,
                sent_count=sent,
                failed_count=failed,
                remaining_count=max(0, total - processed),
                progress_percent=processed / total * 100 if total else 0.0,
            )

    async def cancel(self, broadcast_id: UUID, admin_id: int) -> bool:
        """Cancel a queued job and record the administrator action."""
        async with session_scope(self._session_factory) as session:
            cancelled = await BroadcastRepository(session).cancel(broadcast_id)
            if cancelled:
                await EventRepository(session).create(
                    EventType.BROADCAST_CANCELLED,
                    telegram_id=admin_id,
                    metadata={"broadcast_id": str(broadcast_id)},
                )
            return cancelled

    async def _notify_completion(self, admin_id: int, result: BroadcastResult) -> None:
        text = (
            "<b>Broadcast completed</b>\n\n"
            f"Total: {result.total_count}\n"
            f"Sent: {result.sent_count}\n"
            f"Failed: {result.failed_count}\n"
            f"Blocked: {result.blocked_count}\n"
            f"Other errors: {result.other_failed_count}\n"
            f"Success rate: {result.success_rate:.1f}%"
        )
        try:
            await self._telegram.send_text(admin_id, text)
        except Exception:
            logger.exception(
                "broadcast_completion_notification_failed",
                broadcast_id=result.broadcast_id,
            )

    @staticmethod
    def _request_from_broadcast(broadcast: Broadcast) -> BroadcastRequest:
        return BroadcastRequest(
            content_type=broadcast.content_type,
            text=broadcast.message_text or None,
            file_id=broadcast.file_id,
            parse_mode=broadcast.parse_mode,
            buttons=tuple(
                tuple(BroadcastButton.model_validate(button) for button in row)
                for row in broadcast.buttons
            ),
        )

    @staticmethod
    def _list_item(broadcast: Broadcast) -> BroadcastListItem:
        return BroadcastListItem(
            broadcast_id=broadcast.id,
            created_at=broadcast.created_at,
            admin_telegram_id=broadcast.admin_telegram_id,
            content_type=broadcast.content_type,
            status=broadcast.status,
            total_count=broadcast.total_count,
            sent_count=broadcast.sent_count,
            failed_count=broadcast.failed_count,
            completed_at=broadcast.completed_at,
        )

    @staticmethod
    def _result_from_broadcast(broadcast: Broadcast) -> BroadcastResult:
        return BroadcastResult(
            broadcast_id=str(broadcast.id),
            total_count=broadcast.total_count,
            sent_count=broadcast.sent_count,
            failed_count=broadcast.failed_count,
            blocked_count=broadcast.blocked_count,
            other_failed_count=broadcast.other_failed_count,
        )
