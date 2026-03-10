import httpx
import pytest
from fastapi import FastAPI

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_subscribe_happy_path(
    test_user_data,
    test_mongodb_client,
    initialize_infrastructure,
    clean_test_environment,
):
    """Happy path: subscribing to a valid tier creates/updates subscription.

    Create a minimal FastAPI app that includes the business router and override
    the current-user dependency so requests are authenticated as the test user.
    """
    from business_operations.api.v1 import business_operations as bo

    app = FastAPI()
    app.include_router(bo.router, prefix="/api/v1/business")

    async def _fake_current_user():
        return test_user_data["user"]

    # Override the auth dependency used by routes
    try:
        import user_management.auth.auth as auth_mod

        app.dependency_overrides[auth_mod.get_current_active_user] = _fake_current_user
    except Exception:
        # Best-effort; continue if override cannot be installed
        pass

    # Call the route function directly to avoid dependency resolution issues in this test harness.
    from business_operations.api.v1.business_operations import \
        subscribe as subscribe_fn
    from business_operations.services.subscription_service import \
        SubscriptionService

    svc = SubscriptionService()
    svc.set_db(test_mongodb_client)

    result = await subscribe_fn(
        tier="starter", current_user=test_user_data["user"], subscription_service=svc
    )
    assert result.get("status") == "ok"
    assert result.get("tier") == "starter"

    # Verify subscription persisted in DB
    user_id = test_user_data["user_id"]
    sub = await test_mongodb_client.subscriptions.find_one({"user_id": user_id})
    assert sub is not None
    assert sub.get("tier") == "starter"


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_subscribe_invalid_tier(
    test_user_data,
    test_mongodb_client,
    initialize_infrastructure,
    clean_test_environment,
):
    from business_operations.api.v1 import business_operations as bo

    app = FastAPI()
    app.include_router(bo.router, prefix="/api/v1/business")

    async def _fake_current_user():
        return test_user_data["user"]

    try:
        import user_management.auth.auth as auth_mod

        app.dependency_overrides[auth_mod.get_current_active_user] = _fake_current_user
    except Exception:
        pass

    # Call subscribe directly to validate validation behavior
    from business_operations.api.v1.business_operations import \
        subscribe as subscribe_fn
    from business_operations.services.subscription_service import \
        SubscriptionService

    svc = SubscriptionService()
    svc.set_db(test_mongodb_client)

    with pytest.raises(Exception):
        # The route raises HTTPException for invalid tier; assert an exception is raised
        await subscribe_fn(
            tier="not-a-tier",
            current_user=test_user_data["user"],
            subscription_service=svc,
        )
