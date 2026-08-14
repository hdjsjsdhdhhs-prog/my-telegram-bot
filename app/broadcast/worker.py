"""Supervised polling worker for durable broadcast jobs."""

import asyncio
from contextlib import suppress

import structlog

from app.core.config import Settings
from app.services.broadcast_service import BroadcastService

logger = structlog.get_logger(__name__)


class BroadcastWorker:
    """Continuously resume queued jobs until the process is asked to stop."""

    def __init__(self, service: BroadcastService, settings: Settings) -> None:
        self._service = service
        self._settings = settings
        self._stopping = asyncio.Event()

    async def run(self) -> None:
        """Poll durable jobs, isolating failures so the worker stays alive."""
        logger.info("broadcast_worker_started")
        while not self._stopping.is_set():
            try:
                results = await self._service.recover_incomplete(
                    stop_requested=self._stopping.is_set
                )
                for result in results:
                    logger.info(
                        "broadcast_completed",
                        broadcast_id=result.broadcast_id,
                        sent_count=result.sent_count,
                        failed_count=result.failed_count,
                    )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("broadcast_worker_iteration_failed")
            with suppress(TimeoutError):
                await asyncio.wait_for(
                    self._stopping.wait(),
                    timeout=self._settings.broadcast_poll_interval_seconds,
                )
        logger.info("broadcast_worker_stopped")

    def stop(self) -> None:
        """Request graceful worker shutdown."""
        self._stopping.set()
