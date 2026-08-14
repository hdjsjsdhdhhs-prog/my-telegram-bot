"""Persistent runtime business configuration."""

from sqlalchemy import Boolean, CheckConstraint, SmallInteger, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin


class BotSettings(TimestampMixin, Base):
    """Singleton row containing operator-editable bot behavior."""

    __tablename__ = "bot_settings"
    __table_args__ = (CheckConstraint("id = 1", name="ck_bot_settings_singleton"),)

    id: Mapped[int] = mapped_column(
        SmallInteger, primary_key=True, default=1, server_default=text("1")
    )
    subscription_required: Mapped[bool] = mapped_column(Boolean, nullable=False)
    subscription_channel_id: Mapped[str | None] = mapped_column(String(255))
    subscription_channel_url: Mapped[str | None] = mapped_column(String(2048))
    subscription_message: Mapped[str] = mapped_column(Text, nullable=False)
    store_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    support_url: Mapped[str | None] = mapped_column(String(2048))
    welcome_message: Mapped[str] = mapped_column(Text, nullable=False)
    information_message: Mapped[str] = mapped_column(Text, nullable=False)
    new_user_notifications_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
