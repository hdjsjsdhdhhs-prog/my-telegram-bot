"""Telegram user persistence model."""

from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Index,
    Integer,
    String,
    column,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.enums import SubscriptionStatus


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A Telegram user known to the bot."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            column("subscription_status").in_(
                [status.value for status in SubscriptionStatus]
            ),
            name="subscription_status",
        ),
        Index("ix_users_active_created_at", "is_active", "created_at"),
        Index("ix_users_registered_at_id", "registered_at", "id"),
        Index("ix_users_last_activity_at", "last_activity_at"),
        Index("ix_users_username", "username"),
        Index("ix_users_first_name", "first_name"),
        Index(
            "ix_users_subscription_status_checked_at",
            "subscription_status",
            "subscription_checked_at",
        ),
    )

    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    username: Mapped[str | None] = mapped_column(String(255))
    first_name: Mapped[str | None] = mapped_column(String(255))
    last_name: Mapped[str | None] = mapped_column(String(255))
    language_code: Mapped[str | None] = mapped_column(String(16))
    is_bot: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_blocked: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False, index=True
    )
    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
        nullable=False,
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
        nullable=False,
    )
    start_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    last_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subscription_status: Mapped[SubscriptionStatus] = mapped_column(
        Enum(
            SubscriptionStatus,
            name="subscription_status",
            native_enum=False,
            create_constraint=False,
            values_callable=lambda enum_type: [item.value for item in enum_type],
        ),
        default=SubscriptionStatus.UNKNOWN,
        server_default=SubscriptionStatus.UNKNOWN.value,
        nullable=False,
    )
    subscription_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
