import logging
import os
from typing import Any, Optional

from fastapi import Depends, HTTPException, Request, status

from business_operations.services.subscription_service import \
    SubscriptionService
from business_operations.services.usage_tracking_service import \
    UsageTrackingService

logger = logging.getLogger(__name__)

# Import the real active-user dependency used by route-level dependencies.
# Do not provide a silent fallback here; tests should patch the same symbol used by the routes.
from user_management.auth.auth import get_current_active_user  # type: ignore


def _extract_user_id(possible_user: Optional[Any]) -> Optional[str]:
    """Extract a string user id from common attributes on the user object.

    Keep this single helper to centralize attribute probing logic.
    """
    if not possible_user:
        return None
    # Common attribute names used across user models
    for attr in ("id", "user_id", "uuid"):
        user_id = getattr(possible_user, attr, None)
        if user_id:
            return str(user_id)
    return None


async def require_api_quota(
    request: Request, current_user: Optional[Any] = Depends(get_current_active_user)
) -> bool:
    """Dependency to enforce API quota at route-level.

    Core responsibilities:
    - Identify the authenticated user for the request (from dependency or request.state).
    - Ask SubscriptionService to reserve 1 API call.
    - Record usage via UsageTrackingService when allowed.
    - Raise HTTPException with appropriate status codes when not allowed.
    """
    # Skip if quota already handled earlier in middleware for this request
    if getattr(request.state, "api_quota_checked", False):
        return True

    subscription_service = SubscriptionService()
    usage_service = UsageTrackingService()

    # Determine user id from the dependency or request.state (middleware)
    user_id: Optional[str] = _extract_user_id(current_user)
    if not user_id:
        user_id = _extract_user_id(getattr(request.state, "current_user", None))

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required"
        )

    # Ask subscription service to reserve 1 API call
    reserve = await subscription_service.check_and_reserve_api_calls(
        str(user_id), calls=1
    )

    # Minimal debug information kept deliberately small
    logger.debug("Quota reserve result for user_id=%s: %s", user_id, reserve)

    if reserve.get("allowed"):
        await usage_service.record_api_call(str(user_id), route=str(request.url.path))
        setattr(request.state, "api_quota_checked", True)
        return True

    tier = reserve.get("tier")
    if tier == "free":
        # Free-tier users must upgrade when quota exceeded
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Free-tier quota exceeded. Upgrade to continue processing.",
        )

    # Use centralized application config for overage policy
    from ocr_engine.config.factory import get_config

    api_policy = (get_config().billing.api_overage_policy or "allow_overage").lower()
    if api_policy in ("allow_overage", "allow"):
        await usage_service.record_api_call(str(user_id), route=str(request.url.path))
        setattr(request.state, "api_quota_checked", True)
        return True

    # If quota exceeded and policy denies overage, return 429
    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="API quota exceeded"
    )
