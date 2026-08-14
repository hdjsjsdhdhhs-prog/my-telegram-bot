"""Telegram router for mandatory-subscription interactions."""

from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from app.bot.callbacks import SubscriptionAction, SubscriptionCallback
from app.bot.keyboards import main_menu, subscription_gate
from app.bot.texts import (
    SUBSCRIPTION_CHECK_UNAVAILABLE,
    SUBSCRIPTION_CONFIRMED,
    SUBSCRIPTION_STILL_REQUIRED,
)
from app.services.subscription_service import SubscriptionService

router = Router(name=__name__)


@router.callback_query(SubscriptionCallback.filter(F.action == SubscriptionAction.CHECK))
async def check_subscription_handler(
    callback: CallbackQuery,
    subscription_service: SubscriptionService,
) -> None:
    """Recheck current membership through Telegram and update the gate."""
    decision = await subscription_service.check(callback.from_user.id)
    if decision.verification_failed:
        await callback.answer(SUBSCRIPTION_CHECK_UNAVAILABLE, show_alert=True)
        return
    if not decision.allowed:
        await callback.answer(SUBSCRIPTION_STILL_REQUIRED, show_alert=True)
        if isinstance(callback.message, Message):
            await callback.message.edit_reply_markup(
                reply_markup=subscription_gate(decision.settings)
            )
        return
    await callback.answer(SUBSCRIPTION_CONFIRMED)
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            decision.settings.welcome_message,
            reply_markup=main_menu(decision.settings),
            parse_mode=None,
        )
