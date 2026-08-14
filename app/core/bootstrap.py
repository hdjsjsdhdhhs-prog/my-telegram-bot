"""Application composition root and process lifecycle."""

import asyncio

import structlog
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import SimpleEventIsolation
from sqlalchemy.ext.asyncio import AsyncEngine

from app import models  # noqa: F401 - ensure all models are registered in metadata.
from app.bot.gateways import AiogramTelegramGateway
from app.bot.middlewares import RateLimitMiddleware, UserTrackingMiddleware
from app.bot.middlewares.dependencies import DependencyMiddleware
from app.bot.router import create_router
from app.bot.storage import ExpiringMemoryStorage
from app.broadcast.worker import BroadcastWorker
from app.core.config import get_settings
from app.core.container import ApplicationServices
from app.core.exceptions import ConfigurationError
from app.core.logging import configure_logging
from app.database.session import create_engine, create_session_factory

logger = structlog.get_logger(__name__)


async def run_async() -> None:
    """Initialize infrastructure and start polling."""
    settings = get_settings()
    configure_logging(settings)
    bot: Bot | None = None
    engine: AsyncEngine | None = None
    broadcast_worker: BroadcastWorker | None = None
    worker_task: asyncio.Task[None] | None = None
    try:
        if errors := settings.runtime_errors():
            raise ConfigurationError("; ".join(errors))
        bot = Bot(
            settings.bot_token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
            session=AiohttpSession(timeout=settings.telegram_request_timeout_seconds),
        )
        engine = create_engine(settings)
        session_factory = create_session_factory(engine)
        telegram = AiogramTelegramGateway(bot)
        services = ApplicationServices.build(session_factory, telegram, settings)
        await services.bot_settings.get()
        dispatcher = Dispatcher(
            storage=ExpiringMemoryStorage(settings.fsm_state_ttl_seconds),
            events_isolation=SimpleEventIsolation(),
        )
        dispatcher.include_router(create_router(settings))
        dispatcher.update.middleware(RateLimitMiddleware(settings))
        dispatcher.update.middleware(DependencyMiddleware(services))
        dispatcher.update.middleware(UserTrackingMiddleware(services.interactions))
        broadcast_worker = (
            BroadcastWorker(services.broadcasts, settings) if settings.feature_broadcasts else None
        )
        worker_task = (
            asyncio.create_task(broadcast_worker.run(), name="broadcast-worker")
            if broadcast_worker is not None
            else None
        )
        logger.info("bot_starting", polling=settings.polling_enabled)
        if settings.polling_enabled:
            await dispatcher.start_polling(bot, close_bot_session=False)
    except Exception:
        logger.exception("bot_process_failed")
        raise
    finally:
        if broadcast_worker is not None and worker_task is not None:
            broadcast_worker.stop()
            await worker_task
        if bot is not None:
            await bot.session.close()
        if engine is not None:
            await engine.dispose()
        logger.info("bot_stopped")


def run() -> None:
    """Run the async application entry point."""
    try:
        asyncio.run(run_async())
    except KeyboardInterrupt:
        return
    except Exception as exc:
        logger.critical("bot_process_exited", error_type=type(exc).__name__)
        raise SystemExit(1) from None
