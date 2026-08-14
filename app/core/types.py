"""Shared typing protocols for dependency inversion."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.enums import DeliveryFailureKind
from app.schemas.broadcast import BroadcastRequest


@dataclass(frozen=True, slots=True)
class BroadcastDeliveryResult:
    """Classified result of one Telegram broadcast API call."""

    delivered: bool
    failure_kind: DeliveryFailureKind | None = None
    error: str | None = None


class TelegramGateway(Protocol):
    """Minimal Telegram operations needed by application services."""

    async def is_subscribed(self, user_id: int, channel_id: int | str) -> bool: ...

    async def send_text(self, user_id: int, text: str) -> bool: ...

    async def send_broadcast(
        self, user_id: int, request: BroadcastRequest
    ) -> BroadcastDeliveryResult: ...

    async def answer_callback(self, callback_id: str, text: str) -> None: ...


class UserIdSource(Protocol):
    """Source of user IDs for a broadcast snapshot."""

    async def iter_active_ids(self) -> Sequence[int]: ...
