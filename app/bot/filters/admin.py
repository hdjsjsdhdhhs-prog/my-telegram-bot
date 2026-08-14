"""Administrator authorization filter."""

from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message


class AdminFilter(BaseFilter):
    """Allow only configured administrator Telegram IDs."""

    def __init__(self, admin_ids: tuple[int, ...]) -> None:
        self._admin_ids = frozenset(admin_ids)

    async def __call__(self, event: Message | CallbackQuery) -> bool:
        """Return whether the event came from a configured administrator."""
        return event.from_user is not None and event.from_user.id in self._admin_ids
