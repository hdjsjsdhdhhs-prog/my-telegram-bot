"""Stable domain enumerations shared across application layers."""

from enum import StrEnum


class EventType(StrEnum):
    """Business events available to analytics and future integrations."""

    USER_REGISTERED = "user_registered"
    START = "start"
    MINI_APP_OPENED = "mini_app_opened"
    SUBSCRIPTION_CHECKED = "subscription_checked"
    SUBSCRIPTION_PASSED = "subscription_passed"
    SUBSCRIPTION_FAILED = "subscription_failed"
    ADMIN_OPENED = "admin_opened"
    BROADCAST_CREATED = "broadcast_created"
    BROADCAST_STARTED = "broadcast_started"
    BROADCAST_COMPLETED = "broadcast_completed"
    BROADCAST_CANCELLED = "broadcast_cancelled"
    SETTING_CHANGED = "setting_changed"
    USER_SEARCHED = "user_searched"


class BroadcastContentType(StrEnum):
    """Telegram content types supported by the broadcast composer."""

    TEXT = "text"
    PHOTO = "photo"
    VIDEO = "video"
    ANIMATION = "animation"
    DOCUMENT = "document"


class DeliveryFailureKind(StrEnum):
    """Delivery outcomes used to separate permanent and retryable failures."""

    TEMPORARY = "temporary"
    PERMANENT = "permanent"
    BLOCKED = "blocked"


class SubscriptionStatus(StrEnum):
    """Last known, non-authoritative Telegram subscription state."""

    UNKNOWN = "unknown"
    SUBSCRIBED = "subscribed"
    NOT_SUBSCRIBED = "not_subscribed"
    VERIFICATION_FAILED = "verification_failed"


__all__ = [
    "BroadcastContentType",
    "DeliveryFailureKind",
    "EventType",
    "SubscriptionStatus",
]
