"""Generic business-event persistence model."""

from uuid import UUID

from sqlalchemy import JSON, BigInteger, CheckConstraint, Enum, ForeignKey, Index, column
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.enums import EventType


class Event(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One immutable business event used for analytics and integrations."""

    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(
            column("event_type").in_([event_type.value for event_type in EventType]),
            name="event_type",
        ),
        Index("ix_events_type_created_at", "event_type", "created_at"),
        Index("ix_events_user_created_at", "user_id", "created_at"),
        Index("ix_events_telegram_created_at", "telegram_id", "created_at"),
    )

    event_type: Mapped[EventType] = mapped_column(
        Enum(
            EventType,
            name="event_type",
            native_enum=False,
            create_constraint=False,
            values_callable=lambda enum_type: [item.value for item in enum_type],
        ),
        nullable=False,
    )
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    telegram_id: Mapped[int | None] = mapped_column(BigInteger)
    event_metadata: Mapped[dict[str, object]] = mapped_column(
        "metadata", JSON, default=dict, nullable=False
    )
