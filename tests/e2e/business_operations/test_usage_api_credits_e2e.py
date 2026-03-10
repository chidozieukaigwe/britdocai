import pytest

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_get_my_usage_and_api_credits(
    test_user_data,
    test_mongodb_client,
    initialize_infrastructure,
    clean_test_environment,
):
    """Verify `get_my_usage` and `get_api_credits` return expected shapes for a seeded user.

    Call the route functions directly with injected services to avoid HTTP auth complexity
    in the test harness.
    """
    from business_operations.api.v1.business_operations import (
        get_api_credits, get_my_usage)
    from business_operations.services.subscription_service import \
        SubscriptionService
    from business_operations.services.usage_tracking_service import \
        UsageTrackingService

    user = test_user_data["user"]
    user_id = test_user_data["user_id"]

    # Seed/update subscription so quota_limits exist for the billing cycle
    sub_svc = SubscriptionService()
    sub_svc.set_db(test_mongodb_client)
    await sub_svc.update_subscription(
        user_id, "starter", monthly_quota=150, monthly_api_credits=200
    )

    # Create usage service backed by the test motor DB
    usage_svc = UsageTrackingService(db_service=test_mongodb_client)

    # Call route functions directly (bypass HTTP auth middleware)
    usage_resp = await get_my_usage(None, current_user=user, usage_service=usage_svc)
    assert usage_resp.get("user_id") == str(user.id)
    assert "usage" in usage_resp

    credits_resp = await get_api_credits(
        current_user=user, subscription_service=sub_svc
    )
    assert isinstance(credits_resp, dict)
