import logging

from fastapi import Request, status
from fastapi.responses import JSONResponse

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
    current_user = getattr(request.state, "current_user", None)
    user_id = getattr(current_user, "id", None) if current_user else None

    # If no authenticated user, skip quota checks (could be IP-based in future)
    if not user_id:
        return await call_next(request)

    # If a route-level dependency already checked quota, skip middleware reservation to avoid double billing
    api_checked_val = getattr(request.state, "api_quota_checked", False)
    # Only treat as pre-checked if it's explicitly a boolean True; avoids MagicMock/placeholder truthiness in tests
    if isinstance(api_checked_val, bool) and api_checked_val:
        return await call_next(request)

    try:
        # Lazy imports to avoid import-time side-effects (DB/dependency lookups)
        from business_operations.services.subscription_service import (
            SubscriptionService,
        )
        from business_operations.services.usage_tracking_service import (
            UsageTrackingService,
        )
        from ocr_engine.config.factory import get_config

        sub_svc = SubscriptionService()
        usage_svc = UsageTrackingService()

        # units to reserve per API call and usage type label
        call_units = 1
        usage_type = "api"

        reserve = await sub_svc.check_and_reserve_api_calls(
            str(user_id), calls=call_units
        )
        if reserve.get("allowed"):
            # Record the API call usage
            await usage_svc.record_api_call(str(user_id), route=path)
            # Mark that quota has been checked to avoid duplicate reservations downstream
            try:
                setattr(request.state, "api_quota_checked", True)
            except Exception:
                pass
            return await call_next(request)

        # Not allowed - check policy
        # Prefer explicit env override for tests and runtime overrides, fall back to centralized config
        import os

        env_policy = os.getenv("API_OVERAGE_POLICY")
        if env_policy:
            api_policy = env_policy.lower()
        else:
            api_policy = (
                get_config().billing.api_overage_policy or "allow_overage"
            ).lower()
        if api_policy in ("allow_overage", "allow"):
            # record as an API call (marked as overage where appropriate) and continue
            await usage_svc.record_api_call(str(user_id), route=path)
            return await call_next(request)
        else:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": "API quota exceeded"},
            )

    except Exception as e:
        logger.exception(f"API quota middleware error for user {user_id}: {e}")
        # If quota subsystem failed, apply configured overage policy: if hard_limit, deny; otherwise fail-open
        try:
            import os

            api_policy = (os.getenv("API_OVERAGE_POLICY") or "allow_overage").lower()
            if api_policy in ("hard_limit", "hard"):
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "API quota exceeded"},
                )
        except Exception:
            # If we can't read env, keep failing open to avoid blocking
            pass
        return await call_next(request)
