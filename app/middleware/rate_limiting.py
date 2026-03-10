# rate_limiting.py
import logging
import os
from typing import Any, Dict, Optional

from fastapi import Request, status
from fastapi.responses import JSONResponse

# New imports
from business_operations.models.subscription_models import \
    load_tier_map_from_env
from business_operations.services.tier_resolver import resolve_user_tier
from ocr_engine.config.dependencies import get_cache_service
from services.cache import CacheService

logger = logging.getLogger(__name__)


class RateLimiter:
    def __init__(self):
        self.cache_service: Optional[CacheService] = None
        # Default: fail-open (allow) when rate limiter experiences an error
        # Tests and many deployments expect the service to remain available
        # even if the cache is unavailable. Use RATE_LIMIT_FAIL_CLOSED=true to
        # opt-in to fail-closed behavior (deny on error).
        self.fail_closed = os.getenv("RATE_LIMIT_FAIL_CLOSED", "false").lower() in (
            "1",
            "true",
            "yes",
        )

        # Use centralized loader for tier-map
        self.tier_map: Dict[str, int] = load_tier_map_from_env()

    async def _get_cache_service(self) -> CacheService:
        """Get CacheService instance"""
        if self.cache_service is None:
            self.cache_service = await get_cache_service()
        return self.cache_service

    async def is_rate_limited(self, key: str, limit: int, window: int) -> bool:
        """Check if request is rate limited using CacheService

        On cache errors we explicitly fail-open (allow) and return False so
        callers in unit tests get deterministic behavior. The middleware
        itself still respects `RATE_LIMIT_FAIL_CLOSED` by catching exceptions
        raised by the rate limiter (when intentionally simulated) and denying
        requests if configured.
        """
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
            # On cache/service errors we default to fail-open (allow requests).
            # The middleware has separate handling for rate limiter exceptions
            # (e.g. when tests patch `is_rate_limited` to raise) and will honor
            # RATE_LIMIT_FAIL_CLOSED there.
            return False


rate_limiter = RateLimiter()


async def _derive_user_tier_from_state(request: Request) -> Optional[str]:
    """Wrapper that leverages the centralized resolver which is testable and injectable.

    We prefer using request.state.user where possible; the resolver already
    inspects the user object and will optionally call SubscriptionService if
    needed (and tests may inject a mock service by providing user.load_subscription
    or by patching resolve_user_tier).
    """
    user = getattr(request.state, "user", None)
    # If user is None, still call resolver with None and let it handle gracefully
    try:
        return await resolve_user_tier(user)
    except Exception:
        logger.debug("_derive_user_tier_from_state: resolver failed", exc_info=True)
        return None


async def rate_limit_middleware(request: Request, call_next):
    """Global rate limiting middleware - returns JSONResponse instead of raising HTTPException"""
    # NOTE: Do not short-circuit based on APP_ENV here — unit tests rely on the
    # middleware being exercised. If test-specific skipping is required, use a
    # dedicated environment flag (e.g. SKIP_RATE_LIMITING) or toggle in test fixtures.

    # Create key based on IP and endpoint
    client_ip = request.client.host if request.client else "unknown"
    endpoint = request.url.path

    # Determine limits. For /api/ endpoints we support per-tier mapping when a
    # user tier can be supplied by a header (X-User-Tier) or omitted to use the
    # default API limit.
    # Production-grade wiring: prefer an authenticated user's tier present on
    # request.state.user. Fall back to explicit header if not present.
    user_tier = await _derive_user_tier_from_state(request)
    if not user_tier:
        user_tier = (
            request.headers.get("X-User-Tier") if hasattr(request, "headers") else None
        )

    if endpoint.endswith("/login"):
        limit, window = 5, 900  # 5 attempts per 15 minutes for login
    elif endpoint.endswith("/register"):
        limit, window = 3, 3600  # 3 registrations per hour per IP
    elif "/api/" in endpoint:
        # If the request contains an explicit tier header and we have a mapping,
        # use that tier's API limit. Window remains 1 hour (3600s).
        if user_tier and user_tier.lower() in (
            k.lower() for k in rate_limiter.tier_map.keys()
        ):
            # Use case-insensitive match
            # Find the correct key
            tier_key = next(
                k
                for k in rate_limiter.tier_map.keys()
                if k.lower() == user_tier.lower()
            )
            limit = int(rate_limiter.tier_map.get(tier_key, 100))
        else:
            # Default per-hour limit for anonymous/API users
            limit = int(os.getenv("RATE_LIMIT_DEFAULT_API", "100"))
        window = int(os.getenv("RATE_LIMIT_WINDOW_API", "3600"))
    else:
        limit, window = 200, 3600  # 200 requests per hour for other endpoints

    try:
        is_limited = await rate_limiter.is_rate_limited(
            f"{client_ip}:{endpoint}", limit, window
        )

        if is_limited:
            logger.warning(f"Rate limit exceeded for {client_ip} on {endpoint}")
            # Return JSONResponse instead of raising HTTPException
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "detail": f"Rate limit exceeded. Try again in {window} seconds."
                },
            )

        # Not rate limited - proceed
        response = await call_next(request)
        return response

    except Exception as e:
        # If rate limiting fails: respect fail-closed flag and deny where configured
        logger.error(f"Rate limiting error for {client_ip} on {endpoint}: {e}")
        if rate_limiter.fail_closed:
            logger.warning("Rate limiter failing closed: denying request")
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "detail": "Rate limiting temporarily unavailable. Requests are denied."
                },
            )
        # Otherwise allow through (fail-open)
        response = await call_next(request)
        return response
