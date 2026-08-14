"""Part 3 durable delivery, retry, history, and safety tests."""

from collections import defaultdict

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.types import BroadcastDeliveryResult
from app.enums import DeliveryFailureKind
from app.models.broadcast import BroadcastStatus
from app.repositories.broadcasts import BroadcastRepository
from app.repositories.users import UserRepository
from app.schemas.broadcast import BroadcastRequest
from app.services.analytics_service import AnalyticsService
from app.services.broadcast_service import BroadcastService


class OutcomeTelegram:
    """Gateway double with per-user delivery outcome sequences."""

    def __init__(
        self,
        outcomes: dict[int, list[BroadcastDeliveryResult]] | None = None,
    ) -> None:
        self._outcomes = outcomes or {}
        self.attempts: dict[int, int] = defaultdict(int)
        self.requests: list[tuple[int, BroadcastRequest]] = []

    async def is_subscribed(self, user_id: int, channel_id: int | str) -> bool:
        return True

    async def send_text(self, user_id: int, text: str) -> bool:
        return True

    async def send_broadcast(
        self,
        user_id: int,
        request: BroadcastRequest,
    ) -> BroadcastDeliveryResult:
        self.requests.append((user_id, request))
        index = self.attempts[user_id]
        self.attempts[user_id] += 1
        outcomes = self._outcomes.get(user_id, [])
        if index < len(outcomes):
            return outcomes[index]
        return BroadcastDeliveryResult(delivered=True)

    async def answer_callback(self, callback_id: str, text: str) -> None:
        return None


async def _create_users(
    session_factory: async_sessionmaker[AsyncSession],
    *telegram_ids: int,
) -> None:
    async with session_factory() as session:
        repository = UserRepository(session)
        for telegram_id in telegram_ids:
            await repository.upsert(
                telegram_id,
                f"user_{telegram_id}",
                f"User {telegram_id}",
                None,
                "en",
            )
        await session.commit()


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "bot_token": "test-token",
        "broadcast_batch_size": 10,
        "broadcast_delay_seconds": 0,
        "broadcast_retry_limit": 1,
    }
    values.update(overrides)
    return Settings.model_validate(values)


async def test_delivery_classifies_blocked_permanent_and_retryable_failures(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Permanent recipients stop retrying while temporary failures use the retry budget."""
    await _create_users(session_factory, 1, 2, 3, 4)
    temporary = BroadcastDeliveryResult(
        False,
        DeliveryFailureKind.TEMPORARY,
        "network",
    )
    gateway = OutcomeTelegram(
        {
            2: [
                BroadcastDeliveryResult(
                    False,
                    DeliveryFailureKind.BLOCKED,
                    "bot blocked",
                )
            ],
            3: [
                BroadcastDeliveryResult(
                    False,
                    DeliveryFailureKind.PERMANENT,
                    "chat not found",
                )
            ],
            4: [temporary, temporary],
        }
    )
    service = BroadcastService(session_factory, gateway, _settings())
    broadcast_id = await service.create(900, BroadcastRequest(text="Delivery test"))

    result = await service.deliver(broadcast_id)

    assert result.total_count == 4
    assert result.sent_count == 1
    assert result.failed_count == 3
    assert result.blocked_count == 1
    assert result.other_failed_count == 2
    assert gateway.attempts == {1: 1, 2: 1, 3: 1, 4: 2}
    async with session_factory() as session:
        users = UserRepository(session)
        blocked = await users.get_by_telegram_id(2)
        permanent = await users.get_by_telegram_id(3)
        temporary_user = await users.get_by_telegram_id(4)
        assert blocked is not None and blocked.is_blocked and not blocked.is_active
        assert permanent is not None and not permanent.is_active
        assert permanent.is_blocked is False
        assert temporary_user is not None and temporary_user.is_active


async def test_temporary_delivery_can_succeed_on_retry(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """A retryable failure can recover without inflating final failure counters."""
    await _create_users(session_factory, 10)
    gateway = OutcomeTelegram(
        {
            10: [
                BroadcastDeliveryResult(
                    False,
                    DeliveryFailureKind.TEMPORARY,
                    "retry",
                ),
                BroadcastDeliveryResult(delivered=True),
            ]
        }
    )
    service = BroadcastService(session_factory, gateway, _settings())
    broadcast_id = await service.create(900, BroadcastRequest(text="Retry"))

    result = await service.deliver(broadcast_id)

    assert result.sent_count == 1
    assert result.failed_count == 0
    assert gateway.attempts[10] == 2


async def test_completed_broadcast_is_not_sent_twice(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """A duplicate worker invocation returns persisted results without Telegram I/O."""
    await _create_users(session_factory, 20)
    gateway = OutcomeTelegram()
    service = BroadcastService(session_factory, gateway, _settings())
    broadcast_id = await service.create(900, BroadcastRequest(text="Once"))

    first = await service.deliver(broadcast_id)
    second = await service.deliver(broadcast_id)

    assert first == second
    assert gateway.attempts[20] == 1


async def test_preview_does_not_create_a_durable_broadcast(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Preview uses Telegram but leaves persistence untouched until confirmation."""
    gateway = OutcomeTelegram()
    service = BroadcastService(session_factory, gateway, _settings())

    outcome = await service.preview(900, BroadcastRequest(text="Preview"))

    assert outcome.delivered is True
    assert gateway.requests[0][0] == 900
    assert (await service.history(0)).items == ()


async def test_history_details_progress_and_statistics_are_persisted(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Admin history and aggregate views read the existing durable job state."""
    await _create_users(session_factory, 30, 31)
    service = BroadcastService(session_factory, OutcomeTelegram(), _settings())
    broadcast_id = await service.create(900, BroadcastRequest(text="History"))

    queued_progress = await service.progress(broadcast_id)
    result = await service.deliver(broadcast_id)
    history = await service.history(0)
    details = await service.details(broadcast_id)
    statistics = await AnalyticsService(session_factory).broadcast_statistics()

    assert queued_progress is not None
    assert queued_progress.remaining_count == 2
    assert result.sent_count == 2
    assert history.items[0].broadcast_id == broadcast_id
    assert details is not None
    assert details.status is BroadcastStatus.COMPLETED
    assert details.attempts == 2
    assert statistics.total_broadcasts == 1
    assert statistics.completed == 1
    assert statistics.successful_deliveries == 2
    assert statistics.average_success_rate == 100.0


async def test_queued_broadcast_can_be_cancelled_without_delivery(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Cancellation is durable and a later worker pass cannot send the job."""
    await _create_users(session_factory, 40)
    gateway = OutcomeTelegram()
    service = BroadcastService(session_factory, gateway, _settings())
    broadcast_id = await service.create(900, BroadcastRequest(text="Cancel"))

    assert await service.cancel(broadcast_id, 900) is True
    result = await service.deliver(broadcast_id)

    assert result.sent_count == 0
    assert gateway.requests == []
    async with session_factory() as session:
        broadcast = await BroadcastRepository(session).get(broadcast_id)
        assert broadcast is not None
        assert broadcast.status is BroadcastStatus.CANCELLED
        assert broadcast.completed_at is not None
