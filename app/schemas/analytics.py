"""Typed aggregate analytics returned to administrator views."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AnalyticsSnapshot:
    """Headline operational metrics used by the admin dashboard."""

    total_users: int
    active_users: int
    blocked_users: int
    broadcasts: int
    sent_messages: int


@dataclass(frozen=True, slots=True)
class UserStatistics:
    """Efficient SQL aggregates for user lifecycle reporting."""

    total_users: int
    new_today: int
    new_yesterday: int
    new_this_week: int
    new_this_month: int
    active_today: int
    active_this_week: int
    total_starts: int
    average_starts: float
    subscribed_users: int
    blocked_users: int


@dataclass(frozen=True, slots=True)
class BroadcastStatistics:
    """Efficient SQL aggregates for durable broadcasts."""

    total_broadcasts: int
    completed: int
    running: int
    failed: int
    cancelled: int
    attempted_messages: int
    successful_deliveries: int
    failed_deliveries: int
    blocked_users: int
    average_success_rate: float
