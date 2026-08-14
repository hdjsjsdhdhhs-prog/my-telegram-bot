"""Add Part 3 admin, broadcast composition, and delivery analytics fields."""

import sqlalchemy as sa

from alembic import op

revision = "0003_admin_broadcasts"
down_revision = "0002_user_settings_events"
branch_labels = None
depends_on = None

OLD_EVENT_TYPES = (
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
)
NEW_EVENT_TYPES = (*OLD_EVENT_TYPES, "broadcast_cancelled", "setting_changed", "user_searched")


def _event_check(values: tuple[str, ...]) -> str:
    rendered = ", ".join(f"'{value}'" for value in values)
    return f"event_type IN ({rendered})"


def upgrade() -> None:
    """Extend existing tables without introducing parallel domain models."""
    op.create_index("ix_users_registered_at_id", "users", ["registered_at", "id"])
    op.create_index("ix_users_last_activity_at", "users", ["last_activity_at"])
    op.create_index("ix_users_username", "users", ["username"])
    op.create_index("ix_users_first_name", "users", ["first_name"])

    content_type = sa.Enum(
        "text",
        "photo",
        "video",
        "animation",
        "document",
        name="broadcast_content_type",
        native_enum=False,
        create_constraint=True,
    )
    with op.batch_alter_table("broadcasts") as batch_op:
        batch_op.add_column(
            sa.Column(
                "content_type", content_type, server_default="text", nullable=False
            )
        )
        batch_op.add_column(sa.Column("file_id", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("parse_mode", sa.String(length=16), server_default="HTML", nullable=False)
        )
        batch_op.add_column(
            sa.Column("buttons", sa.JSON(), server_default=sa.text("'[]'"), nullable=False)
        )
        batch_op.add_column(
            sa.Column("blocked_count", sa.Integer(), server_default="0", nullable=False)
        )
        batch_op.add_column(
            sa.Column("other_failed_count", sa.Integer(), server_default="0", nullable=False)
        )

    with op.batch_alter_table("broadcast_recipients") as batch_op:
        batch_op.add_column(
            sa.Column(
                "permanent_failure", sa.Boolean(), server_default=sa.false(), nullable=False
            )
        )
        batch_op.add_column(
            sa.Column("blocked", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.create_unique_constraint(
            "uq_broadcast_recipient_telegram", ["broadcast_id", "telegram_id"]
        )
        batch_op.create_index(
            "ix_broadcast_recipients_delivery_queue",
            [
                "broadcast_id",
                "sent",
                "permanent_failure",
                "attempts",
                "telegram_id",
            ],
        )

    with op.batch_alter_table("events") as batch_op:
        batch_op.drop_constraint("event_type", type_="check")
        batch_op.create_check_constraint("event_type", _event_check(NEW_EVENT_TYPES))


def downgrade() -> None:
    """Restore the Part 2 schema."""
    with op.batch_alter_table("events") as batch_op:
        batch_op.drop_constraint("event_type", type_="check")
        batch_op.create_check_constraint("event_type", _event_check(OLD_EVENT_TYPES))

    with op.batch_alter_table("broadcast_recipients") as batch_op:
        batch_op.drop_index("ix_broadcast_recipients_delivery_queue")
        batch_op.drop_constraint("uq_broadcast_recipient_telegram", type_="unique")
        batch_op.drop_column("blocked")
        batch_op.drop_column("permanent_failure")

    with op.batch_alter_table("broadcasts") as batch_op:
        batch_op.drop_constraint("broadcast_content_type", type_="check")
        batch_op.drop_column("other_failed_count")
        batch_op.drop_column("blocked_count")
        batch_op.drop_column("buttons")
        batch_op.drop_column("parse_mode")
        batch_op.drop_column("file_id")
        batch_op.drop_column("content_type")

    op.drop_index("ix_users_first_name", table_name="users")
    op.drop_index("ix_users_username", table_name="users")
    op.drop_index("ix_users_last_activity_at", table_name="users")
    op.drop_index("ix_users_registered_at_id", table_name="users")
