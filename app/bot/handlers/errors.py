"""Centralized aiogram error handling."""

import structlog
from aiogram import Router
from aiogram.types import ErrorEvent

from app.core.exceptions import AppError, SubscriptionVerificationError, UserNotSubscribedError

logger = structlog.get_logger(__name__)
router = Router(name=__name__)


@router.error()
async def error_handler(event: ErrorEvent) -> bool:
    """Log every handler error and send a safe user-facing response."""
    exception = event.exception
    update = event.update
    logger.error(
        "telegram_update_failed",
        update_id=update.update_id,
        error_type=type(exception).__name__,
        exc_info=(type(exception), exception, exception.__traceback__),
    )
    if update.message is not None:
        if isinstance(exception, UserNotSubscribedError):
            await update.message.answer("Сначала подпишитесь на обязательный канал.")
        elif isinstance(exception, SubscriptionVerificationError):
            await update.message.answer(
                "Telegram не смог проверить подписку. Попробуйте позже."
            )
        elif isinstance(exception, AppError):
            await update.message.answer(str(exception))
        else:
            await update.message.answer("Произошла внутренняя ошибка. Попробуйте позже.")
    elif update.callback_query is not None:
        await update.callback_query.answer(
            "The action could not be completed. Please try again later.",
            show_alert=True,
        )
    return True
