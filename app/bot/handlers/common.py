"""Public user-facing handlers."""

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message

from app.bot.callbacks import MenuAction, MenuCallback
from app.bot.keyboards import main_menu, subscription_gate
from app.bot.texts import MINI_APP_OPEN_EVENT_DATA, SUBSCRIPTION_CHECK_UNAVAILABLE
from app.enums import EventType
from app.services.event_service import EventService
from app.services.settings_service import BotSettingsService
from app.services.start_service import StartService

router = Router(name=__name__)


@router.message(CommandStart())
async def start_handler(message: Message, start_service: StartService) -> None:
    """Delegate the complete start flow and render its access decision."""
    if message.from_user is None:
        return
    result = await start_service.execute(message.from_user.id)
    if result.subscription.allowed:
        await message.answer(
            result.settings.welcome_message,
            reply_markup=main_menu(result.settings),
            parse_mode=None,
        )
        return
    text = (
        SUBSCRIPTION_CHECK_UNAVAILABLE
        if result.subscription.verification_failed
        else result.settings.subscription_message
    )
    await message.answer(
        text,
        reply_markup=subscription_gate(result.settings),
        parse_mode=None,
    )


@router.message(Command("help"))
async def help_handler(message: Message, bot_settings: BotSettingsService) -> None:
    """Show a concise command guide using persistent support configuration."""
    settings = await bot_settings.get()
    support = f"\nSupport: {settings.support_url}" if settings.support_url else ""
    await message.answer(f"Use /start to open the store.{support}", parse_mode=None)


@router.callback_query(MenuCallback.filter(F.action == MenuAction.INFORMATION))
async def information_handler(
    callback: CallbackQuery,
    bot_settings: BotSettingsService,
) -> None:
    """Display the persistent information message."""
    settings = await bot_settings.get()
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(settings.information_message, parse_mode=None)


@router.message(F.web_app_data.data == MINI_APP_OPEN_EVENT_DATA)
async def mini_app_opened_handler(message: Message, events: EventService) -> None:
    """Track the validated open signal sent by the external Mini App."""
    if message.from_user is None:
        return
    await events.record_for_telegram_user(EventType.MINI_APP_OPENED, message.from_user.id)
