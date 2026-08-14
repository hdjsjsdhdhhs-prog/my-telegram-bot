"""Validated persistent bot-settings contracts."""

import re
from typing import Annotated

from pydantic import (
    AnyUrl,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    TypeAdapter,
    field_validator,
    model_validator,
)

_HTTP_URL = TypeAdapter(HttpUrl)
_ANY_URL = TypeAdapter(AnyUrl)
_TELEGRAM_USERNAME = re.compile(r"^@[A-Za-z0-9_]{5,32}$")
MessageText = Annotated[str, Field(min_length=1, max_length=4096)]


def _normalize_http_url(value: str) -> str:
    parsed = _HTTP_URL.validate_python(value)
    if parsed.scheme != "https":
        raise ValueError("Store URL must use https")
    if parsed.host == "example.com":
        raise ValueError("Store URL must not use the example.com placeholder")
    return str(parsed)


def _normalize_telegram_url(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    normalized = value.strip()
    if _TELEGRAM_USERNAME.fullmatch(normalized):
        return f"https://t.me/{normalized[1:]}"
    parsed = _ANY_URL.validate_python(normalized)
    if parsed.scheme not in {"https", "tg"}:
        raise ValueError("Telegram URL must use https or tg")
    if parsed.host == "t.me" and (parsed.path or "").rstrip("/") == "/example":
        raise ValueError("Telegram URL must not use the example channel placeholder")
    return str(parsed)


class BotSettingsData(BaseModel):
    """Immutable, typed runtime view of the persistent settings row."""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    subscription_required: bool
    subscription_channel_id: int | str | None
    subscription_channel_url: str | None
    subscription_message: MessageText
    store_url: str
    support_url: str | None
    welcome_message: MessageText
    information_message: MessageText
    new_user_notifications_enabled: bool

    @field_validator("subscription_channel_id", mode="before")
    @classmethod
    def normalize_channel_id(cls, value: object) -> int | str | None:
        """Keep usernames intact while normalizing numeric Telegram chat IDs."""
        if value is None or value == "":
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            normalized = value.strip()
            if normalized.lstrip("-").isdigit():
                return int(normalized)
            if _TELEGRAM_USERNAME.fullmatch(normalized):
                return normalized
            raise ValueError("Channel ID must be numeric or a public @username")
        raise TypeError("subscription_channel_id must be an integer or username")

    @field_validator("store_url")
    @classmethod
    def validate_store_url(cls, value: str) -> str:
        """Require an HTTP(S) URL accepted by Telegram Web Apps."""
        return _normalize_http_url(value)

    @field_validator("subscription_channel_url", "support_url")
    @classmethod
    def validate_telegram_url(cls, value: str | None) -> str | None:
        """Validate public links and normalize Telegram usernames."""
        return _normalize_telegram_url(value)

    @model_validator(mode="after")
    def validate_subscription_configuration(self) -> "BotSettingsData":
        """Prevent enabling an unusable mandatory-subscription gate."""
        if self.subscription_required and (
            self.subscription_channel_id is None or self.subscription_channel_url is None
        ):
            raise ValueError(
                "subscription channel ID and URL are required when the gate is enabled"
            )
        return self


class BotSettingsUpdate(BaseModel):
    """Partial, validated mutation of runtime business settings."""

    subscription_required: bool | None = None
    subscription_channel_id: int | str | None = None
    subscription_channel_url: str | None = None
    subscription_message: MessageText | None = None
    store_url: str | None = None
    support_url: str | None = None
    welcome_message: MessageText | None = None
    information_message: MessageText | None = None
    new_user_notifications_enabled: bool | None = None

    @field_validator("subscription_channel_id", mode="before")
    @classmethod
    def normalize_channel_id(cls, value: object) -> int | str | None:
        """Apply the same channel identifier rules as the read contract."""
        return BotSettingsData.normalize_channel_id(value)

    @field_validator("store_url")
    @classmethod
    def validate_store_url(cls, value: str | None) -> str | None:
        """Validate the store URL when it is included in a patch."""
        return _normalize_http_url(value) if value is not None else None

    @field_validator("subscription_channel_url", "support_url")
    @classmethod
    def validate_telegram_url(cls, value: str | None) -> str | None:
        """Validate optional Telegram links included in a patch."""
        return _normalize_telegram_url(value)
