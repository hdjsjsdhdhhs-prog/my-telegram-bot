"""Container readiness probe for the polling process's required database."""

import asyncio

from sqlalchemy import text

from app.core.config import get_settings
from app.database.session import create_engine


async def database_is_ready() -> bool:
    """Return whether a short database connection and query succeed."""
    engine = None
    try:
        engine = create_engine(get_settings())
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
    finally:
        if engine is not None:
            await engine.dispose()


def main() -> None:
    """Exit with Docker-compatible readiness status without logging credentials."""
    raise SystemExit(0 if asyncio.run(database_is_ready()) else 1)


if __name__ == "__main__":
    main()
