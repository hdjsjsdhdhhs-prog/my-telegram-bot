"""Regression tests for Part 4 production-hardening guarantees."""

from pathlib import Path
from typing import cast

import pytest
from aiogram.fsm.storage.base import StorageKey
from pytest import MonkeyPatch
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from structlog.typing import WrappedLogger

from app.bot.middlewares.rate_limit import InMemoryRateLimiter, RateLimit
from app.bot.storage import ExpiringMemoryStorage
from app.core.config import Settings, get_settings
from app.core.exceptions import ConfigurationError
from app.core.logging import SensitiveDataRedactor
from app.core.types import BroadcastDeliveryResult
from app.database.session import validate_database_url
from app.health import database_is_ready
from app.models.broadcast import BroadcastStatus
from app.repositories.broadcasts import BroadcastRepository
from app.repositories.users import UserRepository
from app.schemas.broadcast import BroadcastRequest
from app.services.broadcast_service import BroadcastService


class StoppingTelegram:
    """Gateway double that requests worker shutdown after its first delivery."""

    def __init__(self) -> None:
        self.stop_requested = False
        self.recipients: list[int] = []

    async def is_subscribed(self, user_id: int, channel_id: int | str) -> bool:
        return True

    async def send_text(self, user_id: int, text: str) -> bool:
        return True

    async def send_broadcast(
        self, user_id: int, request: BroadcastRequest
    ) -> BroadcastDeliveryResult:
        self.recipients.append(user_id)
        self.stop_requested = True
        return BroadcastDeliveryResult(delivered=True)

    async def answer_callback(self, callback_id: str, text: str) -> None:
        return None


async def _create_users(
    session_factory: async_sessionmaker[AsyncSession], *telegram_ids: int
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


def _broadcast_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "bot_token": "test-token",
        "broadcast_batch_size": 10,
        "broadcast_delay_seconds": 0,
        "broadcast_retry_limit": 0,
    }
    values.update(overrides)
    return Settings.model_validate(values)


async def test_broadcast_shutdown_persists_progress_and_resumes_without_replay(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """A cooperative stop leaves a recoverable job and does not resend committed users."""
    await _create_users(session_factory, 101, 102)
    gateway = StoppingTelegram()
    service = BroadcastService(session_factory, gateway, _broadcast_settings())
    broadcast_id = await service.create(900, BroadcastRequest(text="Shutdown test"))

    interrupted = await service.recover_incomplete(
        stop_requested=lambda: gateway.stop_requested
    )

    assert interrupted == []
    assert gateway.recipients == [101]
    async with session_factory() as session:
        repository = BroadcastRepository(session)
        interrupted_job = await repository.get(broadcast_id)
        assert interrupted_job is not None
        assert interrupted_job.status is BroadcastStatus.RUNNING
        assert interrupted_job.started_at is not None
        original_started_at = interrupted_job.started_at
        assert await repository.total_attempts(broadcast_id) == 1

    gateway.stop_requested = False
    completed = await service.recover_incomplete()

    assert len(completed) == 1
    assert gateway.recipients == [101, 102]
    async with session_factory() as session:
        recovered_job = await BroadcastRepository(session).get(broadcast_id)
        assert recovered_job is not None
        assert recovered_job.status is BroadcastStatus.COMPLETED
        assert recovered_job.started_at == original_started_at


async def test_broadcast_audience_count_and_large_warning_policy(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Confirmation data uses an aggregate active-user count and configured threshold."""
    await _create_users(session_factory, 201, 202)
    service = BroadcastService(
        session_factory,
        StoppingTelegram(),
        _broadcast_settings(broadcast_large_audience_warning_threshold=2),
    )

    audience = await service.audience()

    assert audience.recipient_count == 2
    assert audience.is_large is True


def test_rate_limiter_enforces_atomic_scopes_and_throttles_notices(
    monkeypatch: MonkeyPatch,
) -> None:
    """Sensitive limits reject bursts without consuming unrelated scopes."""
    now = [100.0]
    monkeypatch.setattr("app.bot.middlewares.rate_limit.monotonic", lambda: now[0])
    limiter = InMemoryRateLimiter(window_seconds=5)
    limits = (RateLimit("user", 10), RateLimit("subscription", 2))

    assert limiter.allow(42, limits) is True
    assert limiter.allow(42, limits) is True
    assert limiter.allow(42, limits) is False
    assert limiter.should_notify(42) is True
    assert limiter.should_notify(42) is False

    now[0] += 5.1

    assert limiter.allow(42, limits) is True
    assert limiter.should_notify(42) is True


async def test_fsm_storage_expires_and_removes_abandoned_drafts(
    monkeypatch: MonkeyPatch,
) -> None:
    """In-memory drafts are bounded by TTL and cleared records do not leak keys."""
    now = [10.0]
    monkeypatch.setattr("app.bot.storage.monotonic", lambda: now[0])
    storage = ExpiringMemoryStorage(ttl_seconds=60)
    key = StorageKey(bot_id=1, chat_id=2, user_id=3)
    await storage.set_state(key, "broadcast:composing")
    await storage.set_data(key, {"draft": "content"})

    now[0] += 61

    assert await storage.get_state(key) is None
    assert await storage.get_data(key) == {}
    assert key not in storage.storage


def test_logging_redactor_removes_configured_and_pattern_secrets() -> None:
    """Rendered events cannot expose tokens, URL credentials, or Mini App initData."""
    token = f"{123456789}:{'A' * 32}"
    database_url = "postgresql+asyncpg://bot:super-secret@database:5432/bot"
    redactor = SensitiveDataRedactor(
        Settings(bot_token=token, database_url=database_url)
    )

    result = redactor(
        cast(WrappedLogger, object()),
        "error",
        {
            "event": f"failed {token} {database_url}",
            "payload": "initData=query_id%3Dsecret&user=private",
            "bot_token": token,
        },
    )
    rendered = str(result)

    assert token not in rendered
    assert "super-secret" not in rendered
    assert "query_id" not in rendered
    assert rendered.count("[REDACTED]") >= 3


@pytest.mark.parametrize("url", ["postgresql://host/db", "sqlite:///local.db"])
def test_synchronous_database_drivers_are_rejected(url: str) -> None:
    """Production startup fails early instead of creating a synchronous engine."""
    with pytest.raises(ConfigurationError, match="async driver"):
        validate_database_url(url)


async def test_database_readiness_probe_uses_async_engine(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """The polling container exposes a dependency-level database readiness check."""
    database_path = (tmp_path / "health.db").as_posix()
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{database_path}")
    get_settings.cache_clear()
    try:
        assert await database_is_ready() is True
    finally:
        get_settings.cache_clear()
