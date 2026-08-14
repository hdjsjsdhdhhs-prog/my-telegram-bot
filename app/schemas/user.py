"""Administrator-facing user list and profile contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.enums import EventType, SubscriptionStatus


class UserListItem(BaseModel):
    """Compact user row suitable for paginated menus."""

    user_id: UUID
    telegram_id: int
    username: str | None
    first_name: str | None
    last_name: str | None
    registered_at: datetime
    last_activity_at: datetime
    is_blocked: bool


class UserPage(BaseModel):
    """One bounded page of users."""

    items: tuple[UserListItem, ...]
    page: int
    has_previous: bool
    has_next: bool


class UserProfile(UserListItem):
    """Operational user profile visible to administrators."""

    language_code: str | None
    start_count: int
    last_start_at: datetime | None
    subscription_status: SubscriptionStatus
    subscription_checked_at: datetime | None
    is_active: bool


class UserActivityItem(BaseModel):
    """One recent non-sensitive user event."""

    event_type: EventType
    created_at: datetime
