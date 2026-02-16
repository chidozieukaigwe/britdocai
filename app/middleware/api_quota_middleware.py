from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi import status
import logging
import os

from business_operations.services.subscription_service import SubscriptionService
from business_operations.services.usage_tracking_service import UsageTrackingService

logger = logging.getLogger(__name__)


async def api_quota_middleware(request: Request, call_next):
    """Middleware to enforce per-user API quotas (credits) for endpoints under /api/.

    Behavior:
    - If path does not start with /api/, pass-through.
    - Attempt to reserve 1 API call for the current user via SubscriptionService.check_and_reserve_api_calls.
    - If reserved: call UsageTrackingService.record_api_call(...), continue.
    - If not reserved: consult API_OVERAGE_POLICY (allow_overage/hard_limit). If allow_overage: record usage as overage and continue. If hard_limit: return 429.

    Assumptions:
    - Authentication middleware has already set request.state.current_user with a user id attribute or similar.
    - If no current_user is present, middleware behaves as IP-based or anonymous (here we allow pass-through).
    """
    # Only enforce for API routes
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)

    # Attempt to get current user id from request.state set by auth middleware
    current_user = getattr(request.state, 'current_user', None)
    user_id = getattr(current_user, 'id', None) if current_user else None

    # If no authenticated user, skip quota checks (could be IP-based in future)
    if not user_id:
        return await call_next(request)

    # If a route-level dependency already checked quota, skip middleware reservation to avoid double billing
    api_checked_val = getattr(request.state, 'api_quota_checked', False)
    # Only treat as pre-checked if it's explicitly a boolean True; avoids MagicMock/placeholder truthiness in tests
    if isinstance(api_checked_val, bool) and api_checked_val:
        return await call_next(request)

    try:
        sub_svc = SubscriptionService()
        usage_svc = UsageTrackingService()

        reserve = await sub_svc.check_and_reserve_api_calls(str(user_id), calls=1)
        if reserve.get('allowed'):
            # Record the API call usage
            await usage_svc.record_api_call(str(user_id), route=path)
            # Mark that quota has been checked to avoid duplicate reservations downstream
            try:
                setattr(request.state, 'api_quota_checked', True)
            except Exception:
                pass
            return await call_next(request)

        # Not allowed - check policy
        api_policy = (os.getenv('API_OVERAGE_POLICY') or '').lower()
        if api_policy in ('allow_overage', 'allow'):
            # Record usage and overage
            await usage_svc.record_api_call(str(user_id), route=path)
            try:
                setattr(request.state, 'api_quota_checked', True)
            except Exception:
                pass
            return await call_next(request)

        # Hard limit - deny
        return JSONResponse(status_code=status.HTTP_429_TOO_MANY_REQUESTS, content={"detail": "API quota exceeded"})

    except Exception as e:
        logger.exception(f"API quota middleware error for user {user_id}: {e}")
        # Fail open
        return await call_next(request)
