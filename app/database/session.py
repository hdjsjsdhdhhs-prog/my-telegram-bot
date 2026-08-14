"""Async SQLAlchemy engine and unit-of-work helpers."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings
from app.core.exceptions import ConfigurationError

_SUPPORTED_ASYNC_DRIVERS = frozenset({"postgresql+asyncpg", "sqlite+aiosqlite"})


def create_engine(settings: Settings) -> AsyncEngine:
    """Create an async engine using the configured backend."""
    validate_database_url(settings.database_url)
    ensure_database_parent(settings.database_url)
    return create_async_engine(settings.database_url, pool_pre_ping=True, future=True)


def validate_database_url(database_url: str) -> None:
    """Reject synchronous or unsupported database drivers before engine startup."""
    try:
        driver_name = make_url(database_url).drivername
    except ArgumentError as exc:
        raise ConfigurationError("DATABASE_URL is not a valid SQLAlchemy URL") from exc
    if driver_name not in _SUPPORTED_ASYNC_DRIVERS:
        supported = ", ".join(sorted(_SUPPORTED_ASYNC_DRIVERS))
        raise ConfigurationError(
            f"DATABASE_URL must use an async driver ({supported})"
        )


def ensure_database_parent(database_url: str) -> None:
    """Create a parent directory for file-backed SQLite databases."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        return
    database_path = Path(url.database)
    if database_path.parent != Path("."):
        database_path.parent.mkdir(parents=True, exist_ok=True)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create a reusable async session factory."""
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


@asynccontextmanager
async def session_scope(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Yield one committed-or-rolled-back database unit of work."""
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
