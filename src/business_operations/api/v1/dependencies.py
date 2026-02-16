import os
from fastapi import Request, HTTPException, status, Depends
from business_operations.services.subscription_service import SubscriptionService
from business_operations.services.usage_tracking_service import UsageTrackingService
import logging

logger = logging.getLogger(__name__)

# NOTE: Import auth dependency lazily inside function to avoid circular imports at module import time.
# Try to import the active-user dependency at module import time; fall back to a no-op placeholder to
# avoid import-time circular dependency failures in some test setups. The placeholder returns None so
# the dependency can be used with Depends without raising at import time.
try:
    from user_management.auth.auth import get_current_active_user
except Exception:
    async def get_current_active_user():
        return None


async def require_api_quota(request: Request, current_user=Depends(get_current_active_user)):
    """Dependency to enforce API quota at the route level.

    Simplified rules:
    - Prefer the injected route dependency `current_user` (should be an active user).
    - Fallback to `request.state.current_user` (when auth is implemented as middleware that attaches the user).
    - If no user is available: raise 401.
    - Reserve 1 API call via SubscriptionService.check_and_reserve_api_calls.
    - On allowed: record usage and mark request.state.api_quota_checked = True.
    - On free-tier exceeded: raise 402.
    - If API_OVERAGE_POLICY allows overage, record as overage and allow; otherwise raise 429.

    This function intentionally avoids complex test/override plumbing (dependency_overrides inspection)
    and decoding Authorization headers: those concerns bloat the dependency and should be handled in
    tests or in dedicated middleware/helpers.
    """
    # Avoid double-reserving if middleware already did quota checks for this request
    api_checked_val = getattr(request.state, 'api_quota_checked', False)
    if isinstance(api_checked_val, bool) and api_checked_val:
        return True

    # Initialize services here to keep DI simple and avoid circular import complexity
    subscription_service = SubscriptionService()
    usage_service = UsageTrackingService()

    # Determine user id from provided dependency or request.state (middleware)
    user_id = None

    if current_user:
        user_id = getattr(current_user, 'id', None) or getattr(current_user, 'user_id', None)

    if not user_id:
        current_user_state = getattr(request.state, 'current_user', None)
        if current_user_state:
            user_id = getattr(current_user_state, 'id', None) or getattr(current_user_state, 'user_id', None)

    if not user_id:
        # No authenticated user — enforce fail-closed for route-level dependency
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Authentication required')

    # Reserve 1 API call
    reserve = await subscription_service.check_and_reserve_api_calls(str(user_id), calls=1)

    # Debug logging to help diagnose E2E failures where quota responses differ from expectations
    try:
        logger.debug(f"Quota reserve result for user_id={user_id}: {reserve}")
        logger.debug(f"API_OVERAGE_POLICY={os.getenv('API_OVERAGE_POLICY')}")
    except Exception:
        pass

    if reserve.get('allowed'):
        # Record API call
        await usage_service.record_api_call(str(user_id), route=str(request.url.path))
        # Mark that this route already checked quota to avoid middleware double-reserving
        setattr(request.state, 'api_quota_checked', True)
        return True

    # Not allowed — check tier first for specific handling
    tier = reserve.get('tier')
    if tier == 'free':
        # Free tier exceeded - return 402 Payment Required to match business behavior
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED,
                            detail='Free-tier quota exceeded. Upgrade to continue processing.')

    # consult policy for paid tiers
    api_policy = (os.getenv('API_OVERAGE_POLICY') or '').lower()
    if api_policy in ('allow_overage', 'allow'):
        # Record usage as overage
        await usage_service.record_api_call(str(user_id), route=str(request.url.path))
        setattr(request.state, 'api_quota_checked', True)
        return True

    # hard limit
    raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail='API quota exceeded')
