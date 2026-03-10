from typing import Optional

from business_operations.services.subscription_service import \
    SubscriptionService


async def resolve_user_tier(
    user, subscription_service: Optional[SubscriptionService] = None
) -> Optional[str]:
    """Resolve a user's tier in a lazy, test-friendly way.

    Priority:
      1. If user has attribute `tier` -> return it
      2. If user has attribute `subscription` (dict or object) -> return its tier
      3. Fallback: call subscription_service.get_subscription(user_id) once and return tier if found

    subscription_service may be passed (tests can supply a mock). If not provided,
    a new SubscriptionService() will be instantiated and used (kept minimal to avoid
    importing app API wiring into middleware).
    """
    if user is None:
        return None

    # 1. direct attribute
    tier = getattr(user, "tier", None)
    if tier:
        return str(tier).lower()

    # 2. subscription attribute
    subscription = getattr(user, "subscription", None)
    if isinstance(subscription, dict):
        t = subscription.get("tier")
        if t:
            return str(t).lower()
    elif subscription is not None:
        t = getattr(subscription, "tier", None)
        if t:
            return str(t).lower()

    # 3. metadata
    metadata = getattr(user, "metadata", None)
    if isinstance(metadata, dict):
        t = metadata.get("tier")
        if t:
            return str(t).lower()

    # 4. Fallback: call subscription_service.get_subscription once
    # Accept either an injected service or create a new one lazily.
    svc = subscription_service
    if svc is None:
        try:
            svc = SubscriptionService()
        except Exception:
            return None

    user_id = (
        getattr(user, "id", None)
        or getattr(user, "user_id", None)
        or getattr(user, "_id", None)
    )
    if not user_id:
        return None

    try:
        sub = await svc.get_subscription(str(user_id))
        if sub is None:
            return None
        t = getattr(sub, "tier", None)
        if not t and isinstance(sub, dict):
            t = sub.get("tier")
        if t:
            return str(t).lower()
    except Exception:
        # On any error (DB, network), do not block request; return None to allow rate limiter fallback
        return None

    return None
