"""Validated, centralized application configuration."""

from functools import lru_cache
from typing import Annotated

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables and ``.env``."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    bot_token: str = ""
    database_url: str = "sqlite+aiosqlite:///./data/bot.db"
    redis_url: str | None = None
    admin_ids: Annotated[tuple[int, ...], NoDecode] = ()
    mini_app_url: str = "https://example.com"
    channel_id: Annotated[
        int | str | None,
        Field(validation_alias=AliasChoices("SUBSCRIPTION_CHANNEL_ID", "CHANNEL_ID")),
    ] = None
    channel_url: Annotated[
        str | None,
        Field(validation_alias=AliasChoices("SUBSCRIPTION_CHANNEL_URL", "CHANNEL_URL")),
    ] = None
    support_url: str | None = None
    store_url: str | None = None
    welcome_message: str = "Welcome!"
    information_message: str = "Information about the store will be available here."
    subscription_message: str = "You need to subscribe to our channel to continue."
    new_user_notifications_enabled: bool = True
    log_level: str = "INFO"
    log_json: bool = False
    broadcast_batch_size: Annotated[int, Field(ge=1, le=1000)] = 25
    broadcast_retry_limit: Annotated[int, Field(ge=0, le=20)] = 3
    broadcast_delay_seconds: Annotated[float, Field(ge=0, le=10)] = 0.04
    broadcast_poll_interval_seconds: Annotated[float, Field(gt=0, le=60)] = 1.0
    broadcast_large_audience_warning_threshold: Annotated[
        int, Field(ge=1, le=10_000_000)
    ] = 1000
    telegram_request_timeout_seconds: Annotated[float, Field(gt=0, le=120)] = 30.0
    fsm_state_ttl_seconds: Annotated[int, Field(ge=60, le=604_800)] = 3600
    rate_limit_window_seconds: Annotated[float, Field(gt=0, le=60)] = 5.0
    rate_limit_user_requests: Annotated[int, Field(ge=1, le=1000)] = 30
    rate_limit_sensitive_requests: Annotated[int, Field(ge=1, le=1000)] = 4
    rate_limit_admin_requests: Annotated[int, Field(ge=1, le=1000)] = 15
    feature_subscription_gate: Annotated[
        bool,
        Field(validation_alias=AliasChoices("SUBSCRIPTION_REQUIRED", "FEATURE_SUBSCRIPTION_GATE")),
    ] = True
    feature_analytics: bool = True
    feature_broadcasts: bool = True
    polling_enabled: bool = True

    @field_validator("admin_ids", mode="before")
    @classmethod
    def parse_admin_ids(cls, value: object) -> tuple[int, ...]:
        """Parse comma-separated administrator IDs from an environment variable."""
        if value is None or value == "":
            return ()
        if isinstance(value, str):
            return tuple(int(item.strip()) for item in value.split(",") if item.strip())
        if isinstance(value, (list, tuple, set)):
            return tuple(int(item) for item in value)
        raise TypeError("admin_ids must be a comma-separated string or a sequence")

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        """Normalize and validate the configured log level."""
        normalized = value.upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("log_level must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
        return normalized

    @field_validator("channel_id", mode="before")
    @classmethod
    def parse_channel_id(cls, value: object) -> int | str | None:
        """Normalize numeric channel IDs while preserving ``@username`` values."""
        if value is None or value == "":
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.lstrip("-").isdigit():
            return int(value)
        if isinstance(value, str):
            return value.strip()
        raise TypeError("channel_id must be an integer or Telegram channel username")

    def runtime_errors(self) -> tuple[str, ...]:
        """Return configuration errors that prevent the Telegram process from starting."""
        errors: list[str] = []
        if not self.bot_token or self.bot_token == "replace-me":
            errors.append("BOT_TOKEN must contain a real Telegram bot token")
        elif not self._has_valid_bot_token_shape(self.bot_token):
            errors.append("BOT_TOKEN format is invalid")
        return tuple(errors)

    @staticmethod
    def _has_valid_bot_token_shape(value: str) -> bool:
        bot_id, separator, secret = value.partition(":")
        return bool(separator and bot_id.isdigit() and len(secret) >= 20)

    def initial_store_url(self) -> str:
        """Resolve the preferred first-run store URL with legacy fallback."""
        if self.store_url and self.store_url != "https://example.com":
            return self.store_url
        return self.mini_app_url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide immutable configuration snapshot."""
    return Settings()
