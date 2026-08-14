"""User registration and lifecycle use cases."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database.session import session_scope
from app.enums import EventType
from app.models.user import User
from app.repositories.events import EventRepository
from app.repositories.users import UserRepository
from app.schemas.user import UserActivityItem, UserListItem, UserPage, UserProfile

ADMIN_USER_PAGE_SIZE = 8
ADMIN_USER_ACTIVITY_LIMIT = 10


@dataclass(frozen=True, slots=True)
class TelegramUserData:
    """Validated Telegram identity data accepted from an update."""

    telegram_id: int
    username: str | None
    first_name: str | None
    last_name: str | None
    language_code: str | None
    is_bot: bool = False


@dataclass(frozen=True, slots=True)
class UserRegistrationResult:
    """Registration result used for first-contact side effects."""

    user_id: UUID
    telegram_id: int
    username: str | None
    first_name: str | None
    last_name: str | None
    registered_at: datetime
    total_users: int
    is_new: bool


class UserService:
    """Manage users inside short transactions without aiogram dependencies."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def register(self, data: TelegramUserData) -> UserRegistrationResult:
        """Create or refresh a user and record first registration atomically."""
        async with session_scope(self._session_factory) as session:
            repository = UserRepository(session)
            upsert = await repository.upsert(
                telegram_id=data.telegram_id,
                username=data.username,
                first_name=data.first_name,
                last_name=data.last_name,
                language_code=data.language_code,
                is_bot=data.is_bot,
            )
            if upsert.created:
                await EventRepository(session).create(
                    EventType.USER_REGISTERED,
                    user_id=upsert.user.id,
                    telegram_id=data.telegram_id,
                )
            total_users = await repository.total_count()
            return UserRegistrationResult(
                user_id=upsert.user.id,
                telegram_id=upsert.user.telegram_id,
                username=upsert.user.username,
                first_name=upsert.user.first_name,
                last_name=upsert.user.last_name,
                registered_at=upsert.user.registered_at,
                total_users=total_users,
                is_new=upsert.created,
            )

    async def record_start(self, telegram_id: int) -> None:
        """Increment the start counter and persist a START event atomically."""
        async with session_scope(self._session_factory) as session:
            user = await UserRepository(session).record_start(telegram_id)
            await EventRepository(session).create(
                EventType.START,
                user_id=user.id,
                telegram_id=telegram_id,
                metadata={"start_count": user.start_count},
            )

    async def list_users(self, page: int, *, blocked_only: bool = False) -> UserPage:
        """Return one stable, bounded user page for the admin panel."""
        normalized_page = max(0, page)
        async with session_scope(self._session_factory) as session:
            result = await UserRepository(session).list_page(
                normalized_page,
                ADMIN_USER_PAGE_SIZE,
                blocked_only=blocked_only,
            )
            return UserPage(
                items=tuple(self._list_item(user) for user in result.items),
                page=result.page,
                has_previous=result.has_previous,
                has_next=result.has_next,
            )

    async def search_users(self, query: str, page: int, admin_id: int) -> UserPage:
        """Search users by indexed identifiers or bounded name prefixes."""
        normalized = query.strip()
        if not normalized or len(normalized) > 255:
            raise ValueError("Enter a Telegram ID, username, or name prefix")
        normalized_page = max(0, page)
        async with session_scope(self._session_factory) as session:
            result = await UserRepository(session).search(
                normalized, normalized_page, ADMIN_USER_PAGE_SIZE
            )
            await EventRepository(session).create(
                EventType.USER_SEARCHED,
                telegram_id=admin_id,
                metadata={
                    "query_type": "telegram_id"
                    if normalized.lstrip("@-").isdigit()
                    else "name",
                    "result_count": len(result.items),
                },
            )
            return UserPage(
                items=tuple(self._list_item(user) for user in result.items),
                page=result.page,
                has_previous=result.has_previous,
                has_next=result.has_next,
            )

    async def profile(self, user_id: UUID) -> UserProfile | None:
        """Return one administrator-facing user profile."""
        async with session_scope(self._session_factory) as session:
            user = await UserRepository(session).get(user_id)
            if user is None:
                return None
            return UserProfile(
                **self._list_item(user).model_dump(),
                language_code=user.language_code,
                start_count=user.start_count,
                last_start_at=user.last_start_at,
                subscription_status=user.subscription_status,
                subscription_checked_at=user.subscription_checked_at,
                is_active=user.is_active,
            )

    async def recent_activity(self, user_id: UUID) -> tuple[UserActivityItem, ...]:
        """Return a bounded list of recent generic events for a user."""
        async with session_scope(self._session_factory) as session:
            events = await EventRepository(session).recent_for_user(
                user_id, ADMIN_USER_ACTIVITY_LIMIT
            )
            return tuple(
                UserActivityItem(event_type=event.event_type, created_at=event.created_at)
                for event in events
            )

    @staticmethod
    def _list_item(user: User) -> UserListItem:
        """Map one ORM user without leaking it beyond the transaction boundary."""
        return UserListItem(
            user_id=user.id,
            telegram_id=user.telegram_id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
            registered_at=user.registered_at,
            last_activity_at=user.last_activity_at,
            is_blocked=user.is_blocked,
        )
