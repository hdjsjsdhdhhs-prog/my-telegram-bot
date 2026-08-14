"""Database operations for persistent runtime settings."""

from collections.abc import Mapping

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bot_settings import BotSettings

SETTINGS_ROW_ID = 1


class BotSettingsRepository:
    """Read and mutate the singleton settings row."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self) -> BotSettings | None:
        """Return the singleton settings row when initialized."""
        return await self._session.get(BotSettings, SETTINGS_ROW_ID)

    async def create_if_missing(self, values: Mapping[str, object]) -> BotSettings:
        """Initialize defaults once without overwriting operator changes."""
        payload = {"id": SETTINGS_ROW_ID, **values}
        dialect_name = self._session.get_bind().dialect.name
        if dialect_name == "postgresql":
            await self._session.execute(
                postgresql_insert(BotSettings)
                .values(**payload)
                .on_conflict_do_nothing(index_elements=[BotSettings.id])
            )
        elif dialect_name == "sqlite":
            await self._session.execute(
                sqlite_insert(BotSettings)
                .values(**payload)
                .on_conflict_do_nothing(index_elements=[BotSettings.id])
            )
        elif await self.get() is None:
            self._session.add(BotSettings(**payload))
            await self._session.flush()
        settings = await self.get()
        if settings is None:
            raise RuntimeError("Bot settings could not be initialized")
        return settings

    async def update(self, values: Mapping[str, object]) -> BotSettings:
        """Apply a validated partial update to the singleton row."""
        if values:
            await self._session.execute(
                update(BotSettings).where(BotSettings.id == SETTINGS_ROW_ID).values(**values)
            )
        settings = await self.get()
        if settings is None:
            raise RuntimeError("Bot settings are not initialized")
        return settings
