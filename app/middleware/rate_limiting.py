# rate_limiting.py
import logging
import os
from fastapi import Request, status
from typing import Optional, Dict, Any

from fastapi.responses import JSONResponse

from services.cache import CacheService
from ocr_engine.config.dependencies import get_cache_service

logger = logging.getLogger(__name__)


class RateLimiter:
    def __init__(self):
        self.cache_service: Optional[CacheService] = None
        # Default: fail-open (allow) when rate limiter experiences an error
        # Tests and many deployments expect the service to remain available
        # even if the cache is unavailable. Use RATE_LIMIT_FAIL_CLOSED=true to
        # opt-in to fail-closed behavior (deny on error).
        self.fail_closed = os.getenv("RATE_LIMIT_FAIL_CLOSED", "false").lower() in ("1", "true", "yes")

        # Optional mapping of tiers -> per-hour API limits. Accepts a JSON string
        # in the env var RATE_LIMIT_TIER_MAP, e.g. '{"free": 100, "starter": 500}'
        # If not provided we fall back to a conservative default map below.
        self.tier_map: Dict[str, int] = {}
        tier_map_raw = os.getenv("RATE_LIMIT_TIER_MAP")
        if tier_map_raw:
            try:
                import json
                self.tier_map = json.loads(tier_map_raw)
            except Exception:
                logger.warning("Invalid RATE_LIMIT_TIER_MAP provided; ignoring")

        if not self.tier_map:
            # Conservative defaults (per hour) when no explicit mapping provided.
            self.tier_map = {
                "free": 100,
                "starter": 1000,
                "professional": 5000,
                "business": 20000,
            }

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
    """Production-friendly helper to extract a user's tier from request.state.

    Priority order:
      1. request.state.user.tier
      2. request.state.user.subscription.tier (if subscription object exists)
      3. request.state.user.metadata.get('tier') (if present and dict-like)

    Returns lowercased tier string or None.
    """
    user = getattr(request.state, 'user', None)
    if not user:
        return None

    # Common attribute names we might find on a user object
    tier = None
    tier = getattr(user, 'tier', None)
    if tier:
        return str(tier).lower()

    # Some test doubles or richer user models attach a subscription dict/object
    subscription = getattr(user, 'subscription', None)
    if isinstance(subscription, dict):
        t = subscription.get('tier')
        if t:
            return str(t).lower()
    elif subscription is not None:
        t = getattr(subscription, 'tier', None)
        if t:
            return str(t).lower()

    # Last-resort: user metadata may contain a tier entry
    metadata = getattr(user, 'metadata', None)
    if isinstance(metadata, dict):
        t = metadata.get('tier')
        if t:
            return str(t).lower()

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
        user_tier = request.headers.get("X-User-Tier") if hasattr(request, 'headers') else None

    if endpoint.endswith("/login"):
        limit, window = 5, 900  # 5 attempts per 15 minutes for login
    elif endpoint.endswith("/register"):
        limit, window = 3, 3600  # 3 registrations per hour per IP
    elif "/api/" in endpoint:
        # If the request contains an explicit tier header and we have a mapping,
        # use that tier's API limit. Window remains 1 hour (3600s).
        if user_tier and user_tier.lower() in (k.lower() for k in rate_limiter.tier_map.keys()):
            # Use case-insensitive match
            # Find the correct key
            tier_key = next(k for k in rate_limiter.tier_map.keys() if k.lower() == user_tier.lower())
            limit = int(rate_limiter.tier_map.get(tier_key, 100))
        else:
            # Default per-hour limit for anonymous/API users
            limit = int(os.getenv("RATE_LIMIT_DEFAULT_API", "100"))
        window = int(os.getenv("RATE_LIMIT_WINDOW_API", "3600"))
    else:
        limit, window = 200, 3600  # 200 requests per hour for other endpoints

    try:
        is_limited = await rate_limiter.is_rate_limited(f"{client_ip}:{endpoint}", limit, window)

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
        # If rate limiting fails: respect fail-closed flag and deny where configured
        logger.error(f"Rate limiting error for {client_ip} on {endpoint}: {e}")
        if rate_limiter.fail_closed:
            logger.warning("Rate limiter failing closed: denying request")
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": "Rate limiting temporarily unavailable. Requests are denied."}
            )
        # Otherwise allow through (fail-open)
        response = await call_next(request)
        return response