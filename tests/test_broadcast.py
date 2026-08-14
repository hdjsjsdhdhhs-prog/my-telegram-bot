"""Integration tests for durable broadcast orchestration."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import models  # noqa: F401
from app.core.config import Settings
from app.core.types import BroadcastDeliveryResult
from app.enums import EventType
from app.models.broadcast import BroadcastStatus
from app.repositories.broadcasts import BroadcastRepository
from app.repositories.events import EventRepository
from app.repositories.users import UserRepository
from app.schemas.broadcast import BroadcastRequest
from app.services.broadcast_service import BroadcastService


class RecordingTelegram:
    """Gateway double that records successful deliveries."""

    def __init__(self) -> None:
        self.messages: list[tuple[int, BroadcastRequest]] = []

    async def is_subscribed(self, user_id: int, channel_id: int | str) -> bool:
        return True

    async def send_text(self, user_id: int, text: str) -> bool:
        return True

    async def send_broadcast(
        self, user_id: int, request: BroadcastRequest
    ) -> BroadcastDeliveryResult:
        self.messages.append((user_id, request))
        return BroadcastDeliveryResult(delivered=True)

    async def answer_callback(self, callback_id: str, text: str) -> None:
        return None


async def test_broadcast_is_snapshotted_delivered_and_finalized(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """The service persists first, sends later, and returns exact counters."""
    async with session_factory() as session:
        repository = UserRepository(session)
        await repository.upsert(1, None, "One", None, "ru")
        await repository.upsert(2, None, "Two", None, "ru")
        await session.commit()

    gateway = RecordingTelegram()
    settings = Settings(
        bot_token="test-token",
        broadcast_batch_size=1,
        broadcast_delay_seconds=0,
    )
    service = BroadcastService(session_factory, gateway, settings)
    broadcast_id = await service.create(99, BroadcastRequest(text="Plain <text>"))
    result = await service.deliver(broadcast_id)

    assert result.total_count == 2
    assert result.sent_count == 2
    assert result.failed_count == 0
    assert [(user_id, request.text) for user_id, request in gateway.messages] == [
        (1, "Plain <text>"),
        (2, "Plain <text>"),
    ]
    async with session_factory() as session:
        events = await EventRepository(session).for_telegram_user(99)
        assert [event.event_type for event in events] == [
            EventType.BROADCAST_CREATED,
            EventType.BROADCAST_STARTED,
            EventType.BROADCAST_COMPLETED,
        ]


async def test_recovery_preserves_original_broadcast_start_time(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Resuming a running job must not replace its original start timestamp."""
    async with session_factory() as session:
        await UserRepository(session).upsert(10, None, "Recipient", None, "en")
        await session.commit()

    gateway = RecordingTelegram()
    service = BroadcastService(
        session_factory,
        gateway,
        Settings(
            bot_token="test-token",
            broadcast_delay_seconds=0,
        ),
    )
    broadcast_id = await service.create(99, BroadcastRequest(text="Resume me"))
    async with session_factory() as session:
        repository = BroadcastRepository(session)
        broadcast = await repository.get(broadcast_id)
        assert broadcast is not None
        await repository.mark_running(broadcast_id)
        await session.commit()
    async with session_factory() as session:
        started = await BroadcastRepository(session).get(broadcast_id)
        assert started is not None
        original_started_at = started.started_at

    results = await service.recover_incomplete()

    assert len(results) == 1
    async with session_factory() as session:
        recovered = await BroadcastRepository(session).get(broadcast_id)
        assert recovered is not None
        assert recovered.status is BroadcastStatus.COMPLETED
        assert recovered.started_at == original_started_at
