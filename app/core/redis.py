"""Optional Redis infrastructure kept behind a small factory."""

from redis.asyncio import Redis  # type: ignore[import-not-found]

from app.core.config import Settings


def create_redis(settings: Settings) -> Redis | None:
    """Create an async Redis client when ``REDIS_URL`` is configured."""
    if not settings.redis_url:
        return None
    return Redis.from_url(settings.redis_url, decode_responses=True)
