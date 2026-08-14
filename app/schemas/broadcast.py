"""Validated broadcast composition, progress, and history contracts."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    TypeAdapter,
    field_validator,
    model_validator,
)

from app.enums import BroadcastContentType
from app.models.broadcast import BroadcastStatus

TELEGRAM_TEXT_LIMIT = 4096
TELEGRAM_CAPTION_LIMIT = 1024
BROADCAST_BUTTON_TEXT_LIMIT = 64
BROADCAST_BUTTON_LIMIT = 20
BROADCAST_BUTTONS_PER_ROW_LIMIT = 8
_HTTPS_URL = TypeAdapter(HttpUrl)


class BroadcastButton(BaseModel):
    """One validated URL button embedded in a broadcast snapshot."""

    model_config = ConfigDict(frozen=True)

    text: Annotated[str, Field(min_length=1, max_length=BROADCAST_BUTTON_TEXT_LIMIT)]
    url: str

    @field_validator("text", mode="before")
    @classmethod
    def normalize_text(cls, value: object) -> object:
        """Trim button labels before applying length constraints."""
        return value.strip() if isinstance(value, str) else value

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        """Allow only Telegram-compatible HTTPS destinations."""
        parsed = _HTTPS_URL.validate_python(value.strip())
        if parsed.scheme != "https":
            raise ValueError("Broadcast button URLs must use https")
        return str(parsed)


class BroadcastRequest(BaseModel):
    """Immutable message composition confirmed by an administrator."""

    model_config = ConfigDict(frozen=True)

    content_type: BroadcastContentType = BroadcastContentType.TEXT
    text: str | None = None
    file_id: Annotated[str | None, Field(max_length=2048)] = None
    parse_mode: str = "HTML"
    buttons: tuple[tuple[BroadcastButton, ...], ...] = ()

    @model_validator(mode="after")
    def validate_composition(self) -> "BroadcastRequest":
        """Enforce Telegram content, caption, and inline keyboard limits."""
        text = self.text or ""
        if self.content_type is BroadcastContentType.TEXT:
            if not text.strip():
                raise ValueError("Text broadcasts require non-empty text")
            if len(text) > TELEGRAM_TEXT_LIMIT:
                raise ValueError(f"Text exceeds the {TELEGRAM_TEXT_LIMIT} character limit")
            if self.file_id is not None:
                raise ValueError("Text broadcasts cannot contain a media file ID")
        else:
            if not self.file_id:
                raise ValueError("Media broadcasts require a Telegram file ID")
            if len(text) > TELEGRAM_CAPTION_LIMIT:
                raise ValueError(
                    f"Caption exceeds the {TELEGRAM_CAPTION_LIMIT} character limit"
                )
        if self.parse_mode != "HTML":
            raise ValueError("HTML is the only supported broadcast parse mode")
        if any(not row for row in self.buttons):
            raise ValueError("Broadcast button rows cannot be empty")
        if any(len(row) > BROADCAST_BUTTONS_PER_ROW_LIMIT for row in self.buttons):
            raise ValueError(
                f"A row cannot contain more than {BROADCAST_BUTTONS_PER_ROW_LIMIT} buttons"
            )
        if sum(len(row) for row in self.buttons) > BROADCAST_BUTTON_LIMIT:
            raise ValueError(
                f"A broadcast cannot contain more than {BROADCAST_BUTTON_LIMIT} buttons"
            )
        return self


class BroadcastDraft(BaseModel):
    """Small FSM-safe composition that is not persisted before confirmation."""

    content_type: BroadcastContentType
    text: str | None = None
    file_id: str | None = None
    buttons: tuple[tuple[BroadcastButton, ...], ...] = ()


class BroadcastResult(BaseModel):
    """Summary returned after a broadcast completes."""

    broadcast_id: str
    total_count: int = Field(ge=0)
    sent_count: int = Field(ge=0)
    failed_count: int = Field(ge=0)
    blocked_count: int = Field(ge=0, default=0)
    other_failed_count: int = Field(ge=0, default=0)

    @property
    def success_rate(self) -> float:
        """Return the percentage of snapshotted recipients successfully reached."""
        return self.sent_count / self.total_count * 100 if self.total_count else 0.0


class BroadcastAudience(BaseModel):
    """Current eligible audience shown before durable snapshot creation."""

    recipient_count: int = Field(ge=0)
    is_large: bool


class BroadcastListItem(BaseModel):
    """Compact broadcast history item."""

    broadcast_id: UUID
    created_at: datetime
    admin_telegram_id: int
    content_type: BroadcastContentType
    status: BroadcastStatus
    total_count: int
    sent_count: int
    failed_count: int
    completed_at: datetime | None


class BroadcastPage(BaseModel):
    """One stable page of broadcast history."""

    items: tuple[BroadcastListItem, ...]
    page: int
    has_previous: bool
    has_next: bool


class BroadcastDetails(BroadcastListItem):
    """Persisted details and composition for one broadcast."""

    started_at: datetime | None
    blocked_count: int
    other_failed_count: int
    attempts: int
    text: str
    file_id: str | None
    buttons: tuple[tuple[BroadcastButton, ...], ...]


class BroadcastProgress(BaseModel):
    """Current persisted delivery progress."""

    broadcast_id: UUID
    status: BroadcastStatus
    total_count: int
    sent_count: int
    failed_count: int
    remaining_count: int
    progress_percent: float
