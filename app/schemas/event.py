"""Typed values accepted by generic event metadata."""

from datetime import datetime

from pydantic import BaseModel

from app.enums import EventType

type JsonScalar = str | int | float | bool | None
type JsonValue = JsonScalar | list["JsonValue"] | dict[str, "JsonValue"]


class AdminLogItem(BaseModel):
    """One generic event rendered in the administrator audit log."""

    event_type: EventType
    telegram_id: int | None
    metadata: dict[str, object]
    created_at: datetime


class AdminLogPage(BaseModel):
    """One bounded page of administrator audit events."""

    items: tuple[AdminLogItem, ...]
    page: int
    has_previous: bool
    has_next: bool
