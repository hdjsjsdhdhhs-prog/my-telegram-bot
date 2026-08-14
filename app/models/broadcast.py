"""Durable broadcast job models."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    column,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.enums import BroadcastContentType


class BroadcastStatus(StrEnum):
    """Lifecycle states for a broadcast."""

    DRAFT = "draft"
    QUEUED = "queued"
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Broadcast(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A broadcast request and its aggregate delivery counters."""

    __tablename__ = "broadcasts"
    __table_args__ = (
        CheckConstraint(
            column("content_type").in_(
                [content_type.value for content_type in BroadcastContentType]
            ),
            name="broadcast_content_type",
        ),
        Index("ix_broadcasts_status_created_at", "status", "created_at"),
    )

    admin_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content_type: Mapped[BroadcastContentType] = mapped_column(
        Enum(
            BroadcastContentType,
            name="broadcast_content_type",
            native_enum=False,
            create_constraint=False,
            values_callable=lambda enum_type: [item.value for item in enum_type],
        ),
        default=BroadcastContentType.TEXT,
        server_default=BroadcastContentType.TEXT.value,
        nullable=False,
    )
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    file_id: Mapped[str | None] = mapped_column(Text)
    parse_mode: Mapped[str] = mapped_column(
        String(16), default="HTML", server_default="HTML", nullable=False
    )
    buttons: Mapped[list[list[dict[str, str]]]] = mapped_column(
        JSON, default=list, server_default=text("'[]'"), nullable=False
    )
    status: Mapped[BroadcastStatus] = mapped_column(
        Enum(BroadcastStatus, native_enum=False), default=BroadcastStatus.PENDING, nullable=False
    )
    total_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    blocked_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    other_failed_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BroadcastRecipient(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Snapshot of one broadcast recipient and its delivery status."""

    __tablename__ = "broadcast_recipients"
    __table_args__ = (
        Index("ix_broadcast_recipients_broadcast_status", "broadcast_id", "sent"),
        Index(
            "ix_broadcast_recipients_delivery_queue",
            "broadcast_id",
            "sent",
            "permanent_failure",
            "attempts",
            "telegram_id",
        ),
        UniqueConstraint(
            "broadcast_id", "telegram_id", name="uq_broadcast_recipient_telegram"
        ),
    )

    broadcast_id: Mapped[UUID] = mapped_column(
        ForeignKey("broadcasts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sent: Mapped[bool] = mapped_column(default=False, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    permanent_failure: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    blocked: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )
    last_error: Mapped[str | None] = mapped_column(Text)
