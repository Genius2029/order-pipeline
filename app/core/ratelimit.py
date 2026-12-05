from fastapi import Depends, HTTPException, Request

from app.core import cache
from app.core.security import get_current_user
from app.models.user import User


def _too_many_requests(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail="Too many requests, try again later",
        headers={"Retry-After": str(retry_after)},
    )


def ip_rate_limit(scope: str, limit: int, window_seconds: int):
    """No more than `limit` requests per `window_seconds` from a single IP."""

    async def dependency(request: Request):
        ip = request.client.host if request.client else "unknown"
        allowed, retry_after = await cache.hit(f"ratelimit:{scope}:ip:{ip}", limit, window_seconds)
        if not allowed:
            raise _too_many_requests(retry_after)

    return dependency


def user_rate_limit(scope: str, limit: int, window_seconds: int):
    """No more than `limit` requests per `window_seconds` from a single user."""

    async def dependency(current_user: User = Depends(get_current_user)):
        allowed, retry_after = await cache.hit(
            f"ratelimit:{scope}:user:{current_user.id}", limit, window_seconds
        )
        if not allowed:
            raise _too_many_requests(retry_after)

    return dependency