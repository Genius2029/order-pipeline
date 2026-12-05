import json
import logging
import os

import redis.asyncio as redis
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("cache")

redis_client = redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"), decode_responses=True)

CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "60"))
PRODUCTS_VERSION_KEY = "products:version"


async def get_json(key: str):
    """Value from the cache, or None (if not in the cache or if Redis is unavailable)."""
    try:
        raw = await redis_client.get(key)
    except Exception:
        logger.warning("Redis unavailable, cache read skipped")
        return None
    return json.loads(raw) if raw is not None else None


async def set_json(key: str, value, ttl: int = CACHE_TTL_SECONDS) -> None:
    try:
        await redis_client.set(key, json.dumps(value), ex=ttl)
    except Exception:
        logger.warning("Redis unavailable, cache write skipped")


async def products_version() -> str:
    try:
        return await redis_client.get(PRODUCTS_VERSION_KEY) or "0"
    except Exception:
        return "0"


async def invalidate_products() -> None:
    """Invalidates the entire product cache: simply increment the version number."""
    try:
        await redis_client.incr(PRODUCTS_VERSION_KEY)
    except Exception:
        logger.warning("Redis unavailable, product cache was not invalidated")


async def hit(key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
    """Fixed window. Returns (request allowed, number of seconds to wait)."""
    try:
        async with redis_client.pipeline(transaction=True) as pipe:
            pipe.set(key, 0, ex=window_seconds, nx=True)   # create with expiration, if key doesn't exist
            pipe.incr(key)
            pipe.ttl(key)
            _, count, ttl = await pipe.execute()
    except Exception:
        logger.warning("Redis unavailable, rate limit skipped")
        return True, 0
    return count <= limit, max(ttl, 1)