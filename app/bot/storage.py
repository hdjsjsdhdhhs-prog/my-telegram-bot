"""Bounded in-memory FSM storage for noncritical administrator drafts."""

from collections.abc import Mapping
from time import monotonic
from typing import Any

from aiogram.fsm.storage.base import StateType, StorageKey
from aiogram.fsm.storage.memory import MemoryStorage


class ExpiringMemoryStorage(MemoryStorage):
    """Expire abandoned FSM records while preserving aiogram's storage contract."""

    def __init__(self, ttl_seconds: float) -> None:
        super().__init__()
        if ttl_seconds <= 0:
            raise ValueError("FSM state TTL must be positive")
        self._ttl_seconds = ttl_seconds
        self._expires_at: dict[StorageKey, float] = {}
        self._next_cleanup_at = 0.0

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        """Set state and refresh the record lifetime."""
        self._maintain()
        await super().set_state(key, state)
        self._refresh_or_remove(key)

    async def get_state(self, key: StorageKey) -> str | None:
        """Return live state, discarding an expired record first."""
        if not self._is_live(key):
            return None
        return await super().get_state(key)

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        """Set state data and refresh the record lifetime."""
        self._maintain()
        await super().set_data(key, data)
        self._refresh_or_remove(key)

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        """Return a copy of live data, discarding an expired record first."""
        if not self._is_live(key):
            return {}
        return await super().get_data(key)

    async def close(self) -> None:
        """Release all ephemeral records during dispatcher shutdown."""
        self.storage.clear()
        self._expires_at.clear()

    def _is_live(self, key: StorageKey) -> bool:
        now = monotonic()
        self._maintain(now)
        expires_at = self._expires_at.get(key)
        if expires_at is None or expires_at <= now:
            self.storage.pop(key, None)
            self._expires_at.pop(key, None)
            return False
        return True

    def _refresh_or_remove(self, key: StorageKey) -> None:
        record = self.storage.get(key)
        if record is None or (record.state is None and not record.data):
            self.storage.pop(key, None)
            self._expires_at.pop(key, None)
            return
        self._expires_at[key] = monotonic() + self._ttl_seconds

    def _maintain(self, now: float | None = None) -> None:
        current = monotonic() if now is None else now
        if current < self._next_cleanup_at:
            return
        expired = [
            key for key, deadline in self._expires_at.items() if deadline <= current
        ]
        for key in expired:
            self.storage.pop(key, None)
            self._expires_at.pop(key, None)
        self._next_cleanup_at = current + min(self._ttl_seconds, 60.0)
