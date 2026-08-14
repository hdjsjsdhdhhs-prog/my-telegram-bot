"""Typed access to persistent runtime business configuration."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.exceptions import ConfigurationError
from app.database.session import session_scope
from app.enums import EventType
from app.repositories.events import EventRepository
from app.repositories.settings import BotSettingsRepository
from app.schemas.event import JsonValue
from app.schemas.settings import BotSettingsData, BotSettingsUpdate


class BotSettingsService:
    """Initialize, read, and safely update the persistent settings singleton."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        environment: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._defaults: dict[str, object] = {
            "subscription_required": environment.feature_subscription_gate,
            "subscription_channel_id": environment.channel_id,
            "subscription_channel_url": environment.channel_url,
            "subscription_message": environment.subscription_message,
            "store_url": environment.initial_store_url(),
            "support_url": environment.support_url,
            "welcome_message": environment.welcome_message,
            "information_message": environment.information_message,
            "new_user_notifications_enabled": environment.new_user_notifications_enabled,
        }

    async def get(self) -> BotSettingsData:
        """Return settings, initializing environment-backed defaults once."""
        async with session_scope(self._session_factory) as session:
            row = await BotSettingsRepository(session).create_if_missing(
                self._persistence_values(self._defaults)
            )
            return self._validate(row)

    async def update(
        self,
        patch: BotSettingsUpdate,
        *,
        admin_id: int | None = None,
    ) -> BotSettingsData:
        """Persist an explicitly provided, validated settings patch."""
        values = patch.model_dump(exclude_unset=True)
        required_fields = {
            "subscription_required",
            "subscription_message",
            "store_url",
            "welcome_message",
            "information_message",
            "new_user_notifications_enabled",
        }
        if any(values.get(field) is None for field in required_fields if field in values):
            raise ValueError("Required bot settings cannot be cleared")
        async with session_scope(self._session_factory) as session:
            repository = BotSettingsRepository(session)
            current = await repository.create_if_missing(
                self._persistence_values(self._defaults)
            )
            old_values = {name: getattr(current, name) for name in values}
            row = await repository.update(self._persistence_values(values))
            validated = self._validate(row)
            if admin_id is not None and values:
                changed_settings: list[JsonValue] = []
                changed_settings.extend(sorted(values))
                old_metadata = {
                    name: self._json_value(old_values[name]) for name in values
                }
                new_metadata = {
                    name: self._json_value(values[name]) for name in values
                }
                await EventRepository(session).create(
                    EventType.SETTING_CHANGED,
                    telegram_id=admin_id,
                    metadata={
                        "settings": changed_settings,
                        "old": old_metadata,
                        "new": new_metadata,
                    },
                )
            return validated

    async def toggle_subscription_required(self, admin_id: int | None = None) -> BotSettingsData:
        """Invert mandatory subscription through the validated update path."""
        current = await self.get()
        return await self.update(
            BotSettingsUpdate(subscription_required=not current.subscription_required),
            admin_id=admin_id,
        )

    async def toggle_new_user_notifications(
        self, admin_id: int | None = None
    ) -> BotSettingsData:
        """Invert first-registration notifications through the validated update path."""
        current = await self.get()
        return await self.update(
            BotSettingsUpdate(
                new_user_notifications_enabled=not current.new_user_notifications_enabled
            ),
            admin_id=admin_id,
        )

    async def update_store_url(self, value: str, admin_id: int) -> BotSettingsData:
        """Validate and persist the Mini App URL."""
        return await self.update(BotSettingsUpdate(store_url=value), admin_id=admin_id)

    async def update_support_url(self, value: str | None, admin_id: int) -> BotSettingsData:
        """Validate and persist the support URL or Telegram username."""
        return await self.update(BotSettingsUpdate(support_url=value), admin_id=admin_id)

    async def update_subscription_channel(
        self,
        channel_id: int | str,
        channel_url: str,
        admin_id: int,
    ) -> BotSettingsData:
        """Validate and persist independent subscription channel identifiers."""
        return await self.update(
            BotSettingsUpdate(
                subscription_channel_id=channel_id,
                subscription_channel_url=channel_url,
            ),
            admin_id=admin_id,
        )

    async def update_text(
        self,
        setting_name: str,
        value: str,
        admin_id: int,
    ) -> BotSettingsData:
        """Persist one supported operator-editable text setting."""
        patch, _normalized = self._text_patch(setting_name, value)
        return await self.update(patch, admin_id=admin_id)

    @staticmethod
    def validate_store_url(value: str) -> str:
        """Validate and normalize a store URL without persisting a draft."""
        normalized = BotSettingsUpdate(store_url=value).store_url
        if normalized is None:
            raise ValueError("Store URL is required")
        return normalized

    @staticmethod
    def validate_support_url(value: str) -> str | None:
        """Validate and normalize a support destination without persistence."""
        return BotSettingsUpdate(support_url=value).support_url

    @staticmethod
    def validate_subscription_channel(
        channel_id: int | str,
        channel_url: str,
    ) -> tuple[int | str, str]:
        """Validate independent channel identity and navigation values."""
        patch = BotSettingsUpdate(
            subscription_channel_id=channel_id,
            subscription_channel_url=channel_url,
        )
        if patch.subscription_channel_id is None or patch.subscription_channel_url is None:
            raise ValueError("Channel ID and URL are required")
        return patch.subscription_channel_id, patch.subscription_channel_url

    @staticmethod
    def validate_text(setting_name: str, value: str) -> str:
        """Validate one supported message draft without persisting it."""
        _patch, normalized = BotSettingsService._text_patch(setting_name, value)
        return normalized

    @staticmethod
    def _text_patch(
        setting_name: str,
        value: str,
    ) -> tuple[BotSettingsUpdate, str]:
        if setting_name == "welcome_message":
            patch = BotSettingsUpdate(welcome_message=value)
            normalized = patch.welcome_message
        elif setting_name == "information_message":
            patch = BotSettingsUpdate(information_message=value)
            normalized = patch.information_message
        elif setting_name == "subscription_message":
            patch = BotSettingsUpdate(subscription_message=value)
            normalized = patch.subscription_message
        else:
            raise ValueError("Unsupported text setting")
        if normalized is None:
            raise ValueError("Text setting cannot be empty")
        return patch, normalized

    @staticmethod
    def _persistence_values(values: dict[str, object]) -> dict[str, object]:
        """Convert polymorphic Telegram chat IDs to the database string representation."""
        result = dict(values)
        channel_id = result.get("subscription_channel_id")
        if channel_id is not None:
            result["subscription_channel_id"] = str(channel_id)
        return result

    @staticmethod
    def _json_value(value: object) -> JsonValue:
        """Convert supported setting values to explicitly JSON-safe metadata."""
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        return str(value)

    @staticmethod
    def _validate(row: object) -> BotSettingsData:
        """Translate invalid persistent configuration into an application error."""
        try:
            return BotSettingsData.model_validate(row)
        except ValueError as exc:
            raise ConfigurationError(f"Invalid persistent bot settings: {exc}") from exc
