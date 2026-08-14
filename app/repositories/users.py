"""Repository for Telegram users; no business policy lives here."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import SubscriptionStatus
from app.models.user import User


@dataclass(frozen=True, slots=True)
class UserUpsertResult:
    """Database result that distinguishes insertion from profile refresh."""

    user: User
    created: bool


@dataclass(frozen=True, slots=True)
class UserRowsPage:
    """Bounded persistence page used by administrator user views."""

    items: Sequence[User]
    page: int
    has_previous: bool
    has_next: bool


class UserRepository:
    """Database operations for users."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert(
        self,
        telegram_id: int,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        language_code: str | None,
        is_bot: bool = False,
    ) -> UserUpsertResult:
        """Atomically insert or refresh a Telegram user record."""
        now = datetime.now(UTC)
        insert_values = {
            "telegram_id": telegram_id,
            "username": username,
            "first_name": first_name,
            "last_name": last_name,
            "language_code": language_code,
            "is_bot": is_bot,
            "is_active": True,
            "is_blocked": False,
            "registered_at": now,
            "last_activity_at": now,
            "deleted_at": None,
            "updated_at": now,
        }
        update_values = {
            "username": username,
            "first_name": first_name,
            "last_name": last_name,
            "language_code": language_code,
            "is_bot": is_bot,
            "is_active": True,
            "is_blocked": False,
            "last_activity_at": now,
            "deleted_at": None,
            "updated_at": now,
        }
        dialect_name = self._session.get_bind().dialect.name
        if dialect_name == "postgresql":
            statement = (
                postgresql_insert(User)
                .values(**insert_values)
                .on_conflict_do_nothing(index_elements=[User.telegram_id])
                .returning(User.id)
            )
        elif dialect_name == "sqlite":
            statement = (
                sqlite_insert(User)
                .values(**insert_values)
                .on_conflict_do_nothing(index_elements=[User.telegram_id])
                .returning(User.id)
            )
        else:
            return await self._upsert_fallback(
                telegram_id=telegram_id,
                username=username,
                first_name=first_name,
                last_name=last_name,
                language_code=language_code,
                is_bot=is_bot,
                now=now,
            )

        inserted_id = (await self._session.execute(statement)).scalar_one_or_none()
        if inserted_id is not None:
            user = await self._session.get(User, inserted_id)
            if user is None:
                raise RuntimeError("Inserted user could not be reloaded")
            return UserUpsertResult(user=user, created=True)
        updated = await self._session.execute(
            update(User)
            .where(User.telegram_id == telegram_id)
            .values(**update_values)
            .returning(User)
        )
        return UserUpsertResult(user=updated.scalar_one(), created=False)

    async def _upsert_fallback(
        self,
        telegram_id: int,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        language_code: str | None,
        is_bot: bool,
        now: datetime,
    ) -> UserUpsertResult:
        """Provide a portable fallback for unsupported SQLAlchemy dialects."""
        result = await self._session.execute(select(User).where(User.telegram_id == telegram_id))
        user = result.scalar_one_or_none()
        created = user is None
        if user is None:
            user = User(
                telegram_id=telegram_id,
                username=username,
                first_name=first_name,
                last_name=last_name,
                language_code=language_code,
                is_bot=is_bot,
                registered_at=now,
                last_activity_at=now,
            )
            self._session.add(user)
        else:
            user.username = username
            user.first_name = first_name
            user.last_name = last_name
            user.language_code = language_code
            user.is_bot = is_bot
            user.last_activity_at = now
            user.is_active = True
            user.is_blocked = False
            user.deleted_at = None
        await self._session.flush()
        return UserUpsertResult(user=user, created=created)

    async def record_start(self, telegram_id: int) -> User:
        """Atomically increment start activity and return the affected user."""
        now = datetime.now(UTC)
        result = await self._session.execute(
            update(User)
            .where(User.telegram_id == telegram_id)
            .values(
                start_count=User.start_count + 1,
                last_start_at=now,
                last_activity_at=now,
                updated_at=now,
            )
            .returning(User)
        )
        user = result.scalar_one_or_none()
        if user is None:
            raise LookupError(f"Unknown Telegram user: {telegram_id}")
        return user

    async def update_subscription(
        self, telegram_id: int, status: SubscriptionStatus, checked_at: datetime
    ) -> User | None:
        """Store a non-authoritative subscription observation."""
        result = await self._session.execute(
            update(User)
            .where(User.telegram_id == telegram_id)
            .values(
                subscription_status=status,
                subscription_checked_at=checked_at,
                updated_at=checked_at,
            )
            .returning(User)
        )
        return result.scalar_one_or_none()

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        """Load one user by the unique Telegram identifier."""
        result = await self._session.execute(select(User).where(User.telegram_id == telegram_id))
        return result.scalar_one_or_none()

    async def get(self, user_id: UUID) -> User | None:
        """Load one user by internal identifier."""
        return await self._session.get(User, user_id)

    async def list_page(
        self,
        page: int,
        page_size: int,
        *,
        blocked_only: bool = False,
    ) -> UserRowsPage:
        """Return users in stable newest-first pages."""
        filters = [User.deleted_at.is_(None)]
        if blocked_only:
            filters.append(User.is_blocked.is_(True))
        result = await self._session.execute(
            select(User)
            .where(*filters)
            .order_by(User.registered_at.desc(), User.id.desc())
            .offset(page * page_size)
            .limit(page_size + 1)
        )
        rows = list(result.scalars().all())
        return UserRowsPage(
            items=rows[:page_size],
            page=page,
            has_previous=page > 0,
            has_next=len(rows) > page_size,
        )

    async def search(self, query: str, page: int, page_size: int) -> UserRowsPage:
        """Search indexed identifiers or bounded name prefixes without loading all users."""
        normalized = query.strip().lstrip("@")
        if normalized.lstrip("-").isdigit():
            criterion = User.telegram_id == int(normalized)
        else:
            prefix = f"{normalized}%"
            criterion = or_(User.username.like(prefix), User.first_name.like(prefix))
        result = await self._session.execute(
            select(User)
            .where(User.deleted_at.is_(None), criterion)
            .order_by(User.registered_at.desc(), User.id.desc())
            .offset(page * page_size)
            .limit(page_size + 1)
        )
        rows = list(result.scalars().all())
        return UserRowsPage(
            items=rows[:page_size],
            page=page,
            has_previous=page > 0,
            has_next=len(rows) > page_size,
        )

    async def total_count(self) -> int:
        """Count all users that have not been soft-deleted."""
        value = await self._session.scalar(
            select(func.count()).select_from(User).where(User.deleted_at.is_(None))
        )
        return int(value or 0)

    async def active_telegram_ids(self) -> Sequence[int]:
        """Return active, reachable user IDs for a broadcast snapshot."""
        result = await self._session.execute(
            select(User.telegram_id).where(
                User.is_active.is_(True),
                User.is_blocked.is_(False),
                User.deleted_at.is_(None),
            )
        )
        return result.scalars().all()

    async def active_count(self) -> int:
        """Count active, reachable users without loading recipient rows."""
        value = await self._session.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.is_active.is_(True),
                User.is_blocked.is_(False),
                User.deleted_at.is_(None),
            )
        )
        return int(value or 0)

    async def mark_inactive(self, telegram_id: int, *, blocked: bool = False) -> None:
        """Soft-disable a user after Telegram reports they are unreachable."""
        await self._session.execute(
            update(User)
            .where(User.telegram_id == telegram_id)
            .values(is_active=False, is_blocked=blocked, updated_at=datetime.now(UTC))
        )
