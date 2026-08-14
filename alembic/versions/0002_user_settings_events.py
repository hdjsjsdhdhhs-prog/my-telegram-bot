"""Extend users and add runtime settings and generic events."""

import sqlalchemy as sa

from alembic import op

revision = "0002_user_settings_events"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

subscription_status = sa.Enum(
    "unknown",
    "subscribed",
    "not_subscribed",
    "verification_failed",
    name="subscription_status",
    native_enum=False,
    create_constraint=True,
)
event_type = sa.Enum(
    "user_registered",
    "start",
    "mini_app_opened",
    "subscription_checked",
    "subscription_passed",
    "subscription_failed",
    "admin_opened",
    "broadcast_created",
    "broadcast_started",
    "broadcast_completed",
    name="event_type",
    native_enum=False,
    create_constraint=True,
)


def upgrade() -> None:
    """Add user lifecycle fields plus settings and event persistence."""
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "last_seen_at",
            new_column_name="last_activity_at",
            existing_type=sa.DateTime(timezone=True),
            existing_nullable=False,
        )
        batch_op.add_column(
            sa.Column("is_bot", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.add_column(
            sa.Column("is_blocked", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.add_column(
            sa.Column(
                "registered_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column("start_count", sa.Integer(), server_default="0", nullable=False)
        )
        batch_op.add_column(
            sa.Column("last_start_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "subscription_status",
                subscription_status,
                server_default="unknown",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column("subscription_checked_at", sa.DateTime(timezone=True), nullable=True)
        )
    op.execute(sa.text("UPDATE users SET registered_at = created_at"))
    op.create_index("ix_users_is_blocked", "users", ["is_blocked"], unique=False)
    op.create_index(
        "ix_users_subscription_status_checked_at",
        "users",
        ["subscription_status", "subscription_checked_at"],
        unique=False,
    )

    op.create_table(
        "bot_settings",
        sa.Column("id", sa.SmallInteger(), server_default="1", nullable=False),
        sa.Column("subscription_required", sa.Boolean(), nullable=False),
        sa.Column("subscription_channel_id", sa.String(length=255), nullable=True),
        sa.Column("subscription_channel_url", sa.String(length=2048), nullable=True),
        sa.Column("subscription_message", sa.Text(), nullable=False),
        sa.Column("store_url", sa.String(length=2048), nullable=False),
        sa.Column("support_url", sa.String(length=2048), nullable=True),
        sa.Column("welcome_message", sa.Text(), nullable=False),
        sa.Column("information_message", sa.Text(), nullable=False),
        sa.Column("new_user_notifications_enabled", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("id = 1", name="ck_bot_settings_singleton"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_type", event_type, nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_events_type_created_at", "events", ["event_type", "created_at"])
    op.create_index("ix_events_user_created_at", "events", ["user_id", "created_at"])
    op.create_index(
        "ix_events_telegram_created_at", "events", ["telegram_id", "created_at"]
    )


def downgrade() -> None:
    """Restore the original user and broadcast-only schema."""
    op.drop_index("ix_events_telegram_created_at", table_name="events")
    op.drop_index("ix_events_user_created_at", table_name="events")
    op.drop_index("ix_events_type_created_at", table_name="events")
    op.drop_table("events")
    op.drop_table("bot_settings")
    op.drop_index("ix_users_subscription_status_checked_at", table_name="users")
    op.drop_index("ix_users_is_blocked", table_name="users")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("subscription_status", type_="check")
        batch_op.drop_column("subscription_checked_at")
        batch_op.drop_column("subscription_status")
        batch_op.drop_column("last_start_at")
        batch_op.drop_column("start_count")
        batch_op.drop_column("registered_at")
        batch_op.drop_column("is_blocked")
        batch_op.drop_column("is_bot")
        batch_op.alter_column(
            "last_activity_at",
            new_column_name="last_seen_at",
            existing_type=sa.DateTime(timezone=True),
            existing_nullable=False,
        )
