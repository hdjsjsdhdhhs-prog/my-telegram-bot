"""Compose the Telegram update router."""

from aiogram import Router

from app.admin import create_admin_router
from app.bot.handlers import common, errors
from app.core.config import Settings
from app.subscription import router as subscription_router


def create_router(settings: Settings) -> Router:
    """Return the application router tree."""
    router = Router(name="application")
    router.include_router(errors.router)
    router.include_router(common.router)
    router.include_router(subscription_router)
    router.include_router(create_admin_router(settings))
    return router
