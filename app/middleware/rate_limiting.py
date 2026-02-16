# rate_limiting.py
import logging
import os
from fastapi import HTTPException, Request, status
from typing import Optional

from fastapi.responses import JSONResponse

from services.cache import CacheService
from ocr_engine.config.dependencies import get_cache_service

logger = logging.getLogger(__name__)


class RateLimiter:
    def __init__(self):
        self.cache_service: Optional[CacheService] = None

    async def _get_cache_service(self) -> CacheService:
        """Get CacheService instance"""
        if self.cache_service is None:
            self.cache_service = await get_cache_service()
        return self.cache_service

    async def is_rate_limited(self, key: str, limit: int, window: int) -> bool:
        """Check if request is rate limited using CacheService"""
        try:
            # Get CacheService instance
            cache_service = await self._get_cache_service()

            # Create a unique key for rate limiting
            rate_limit_key = f"rate_limit:{key}"

            # Get current value
            current_count_data = await cache_service.get(rate_limit_key)

            if current_count_data is None:
                # First request, set initial count with expiry
                await cache_service.set(rate_limit_key, 1, ttl=window)
                return False

            # Increment the count
            current_count = int(current_count_data)
            new_count = current_count + 1

            # Update the count
            # Note: We need to maintain the original TTL, so we'll get remaining TTL first
            # For simplicity in MVP, we'll just set with the same window
            # This resets the TTL on each increment which is acceptable for rate limiting

            await cache_service.set(rate_limit_key, new_count, ttl=window)

            return new_count > limit

        except Exception as e:
            logger.error(f"Rate limiting error: {e}")
            return False  # Fail open for reliability


rate_limiter = RateLimiter()


async def rate_limit_middleware(request: Request, call_next):
    """Global rate limiting middleware - returns JSONResponse instead of raising HTTPException"""
    # NOTE: Do not short-circuit based on APP_ENV here — unit tests rely on the
    # middleware being exercised. If test-specific skipping is required, use a
    # dedicated environment flag (e.g. SKIP_RATE_LIMITING) or toggle in test fixtures.
    # app_env = os.getenv("APP_ENV", "").lower()
    # if "test" in app_env:
    #     return await call_next(request)

    # Create key based on IP and endpoint
    client_ip = request.client.host if request.client else "unknown"
    endpoint = request.url.path
    key = f"{client_ip}:{endpoint}"

    # Different limits for different endpoints
    if endpoint.endswith("/login"):
        limit, window = 5, 900  # 5 attempts per 15 minutes for login
    elif endpoint.endswith("/register"):
        limit, window = 3, 3600  # 3 registrations per hour per IP
    elif "/api/" in endpoint:
        limit, window = 100, 3600  # 100 requests per hour for API
    else:
        limit, window = 200, 3600  # 200 requests per hour for other endpoints

    try:
        is_limited = await rate_limiter.is_rate_limited(key, limit, window)

        if is_limited:
            logger.warning(f"Rate limit exceeded for {client_ip} on {endpoint}")
            # Return JSONResponse instead of raising HTTPException
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": f"Rate limit exceeded. Try again in {window} seconds."}
            )

        # Not rate limited - proceed
        response = await call_next(request)
        return response

    except Exception as e:
        # If rate limiting fails, fail open and allow the request
        logger.error(f"Rate limiting error for {client_ip} on {endpoint}: {e}")
        response = await call_next(request)
        return response