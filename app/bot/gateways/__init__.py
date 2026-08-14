"""Adapters around aiogram's Bot API."""

import structlog
from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.core.exceptions import SubscriptionVerificationError
from app.core.types import BroadcastDeliveryResult
from app.enums import BroadcastContentType, DeliveryFailureKind
from app.schemas.broadcast import BroadcastRequest

logger = structlog.get_logger(__name__)


def membership_grants_access(status: ChatMemberStatus, *, is_member: bool = False) -> bool:
    """Apply Telegram membership semantics without performing network I/O."""
    if status == ChatMemberStatus.RESTRICTED:
        return is_member
    return status in {
        ChatMemberStatus.MEMBER,
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.CREATOR,
    }


def broadcast_markup(request: BroadcastRequest) -> InlineKeyboardMarkup | None:
    """Translate a validated URL-button snapshot into aiogram markup."""
    if not request.buttons:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=button.text, url=button.url) for button in row]
            for row in request.buttons
        ]
    )


class AiogramTelegramGateway:
    """Translate application Telegram operations into aiogram calls."""

    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    async def is_subscribed(self, user_id: int, channel_id: int | str) -> bool:
        """Return whether Telegram considers a user a channel member."""
        try:
            member = await self._bot.get_chat_member(channel_id, user_id)
        except TelegramAPIError as exc:
            logger.warning(
                "telegram_membership_check_failed",
                error_type=type(exc).__name__,
            )
            raise SubscriptionVerificationError(
                "Telegram could not verify channel membership"
            ) from exc
        return membership_grants_access(
            member.status, is_member=bool(getattr(member, "is_member", False))
        )

    async def send_text(self, user_id: int, text: str) -> bool:
        """Send a user-facing text message."""
        await self._bot.send_message(user_id, text)
        return True

    async def send_broadcast(
        self, user_id: int, request: BroadcastRequest
    ) -> BroadcastDeliveryResult:
        """Send validated broadcast content and classify Telegram failures."""
        markup = broadcast_markup(request)
        try:
            if request.content_type is BroadcastContentType.TEXT:
                await self._bot.send_message(
                    user_id,
                    request.text or "",
                    parse_mode=request.parse_mode,
                    reply_markup=markup,
                )
            elif request.content_type is BroadcastContentType.PHOTO:
                await self._bot.send_photo(
                    user_id,
                    request.file_id or "",
                    caption=request.text,
                    parse_mode=request.parse_mode,
                    reply_markup=markup,
                )
            elif request.content_type is BroadcastContentType.VIDEO:
                await self._bot.send_video(
                    user_id,
                    request.file_id or "",
                    caption=request.text,
                    parse_mode=request.parse_mode,
                    reply_markup=markup,
                )
            elif request.content_type is BroadcastContentType.ANIMATION:
                await self._bot.send_animation(
                    user_id,
                    request.file_id or "",
                    caption=request.text,
                    parse_mode=request.parse_mode,
                    reply_markup=markup,
                )
            elif request.content_type is BroadcastContentType.DOCUMENT:
                await self._bot.send_document(
                    user_id,
                    request.file_id or "",
                    caption=request.text,
                    parse_mode=request.parse_mode,
                    reply_markup=markup,
                )
        except TelegramForbiddenError as exc:
            return BroadcastDeliveryResult(
                delivered=False,
                failure_kind=DeliveryFailureKind.BLOCKED,
                error=str(exc)[:1000],
            )
        except TelegramBadRequest as exc:
            message = str(exc).lower()
            kind = (
                DeliveryFailureKind.BLOCKED
                if "bot was blocked" in message
                else DeliveryFailureKind.PERMANENT
            )
            return BroadcastDeliveryResult(False, kind, str(exc)[:1000])
        except (TelegramRetryAfter, TelegramNetworkError, TelegramServerError) as exc:
            return BroadcastDeliveryResult(
                False, DeliveryFailureKind.TEMPORARY, str(exc)[:1000]
            )
        except TelegramAPIError as exc:
            return BroadcastDeliveryResult(
                False, DeliveryFailureKind.TEMPORARY, str(exc)[:1000]
            )
        return BroadcastDeliveryResult(delivered=True)

    async def answer_callback(self, callback_id: str, text: str) -> None:
        """Acknowledge an inline keyboard callback."""
        await self._bot.answer_callback_query(callback_id, text)
