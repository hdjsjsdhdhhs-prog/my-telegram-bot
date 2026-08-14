"""Reusable public Telegram keyboards built from typed runtime settings."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from app.bot.callbacks import (
    MenuAction,
    MenuCallback,
    SubscriptionAction,
    SubscriptionCallback,
)
from app.bot.texts import (
    CHECK_SUBSCRIPTION_BUTTON,
    INFORMATION_BUTTON,
    STORE_BUTTON,
    SUBSCRIBE_BUTTON,
    SUPPORT_BUTTON,
)
from app.schemas.settings import BotSettingsData


def main_menu(settings: BotSettingsData) -> InlineKeyboardMarkup:
    """Build the accessible main menu from persistent runtime settings."""
    rows = [
        [InlineKeyboardButton(text=STORE_BUTTON, web_app=WebAppInfo(url=settings.store_url))]
    ]
    if settings.support_url:
        rows.append([InlineKeyboardButton(text=SUPPORT_BUTTON, url=settings.support_url)])
    rows.append(
        [
            InlineKeyboardButton(
                text=INFORMATION_BUTTON,
                callback_data=MenuCallback(action=MenuAction.INFORMATION).pack(),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def subscription_gate(settings: BotSettingsData) -> InlineKeyboardMarkup:
    """Build the reusable mandatory-subscription gate."""
    rows: list[list[InlineKeyboardButton]] = []
    if settings.subscription_channel_url:
        rows.append(
            [InlineKeyboardButton(text=SUBSCRIBE_BUTTON, url=settings.subscription_channel_url)]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text=CHECK_SUBSCRIPTION_BUTTON,
                callback_data=SubscriptionCallback(action=SubscriptionAction.CHECK).pack(),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)
