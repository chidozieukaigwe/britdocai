import pytest
from fastapi import FastAPI
import httpx

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_get_my_usage_and_api_credits(test_user_data, test_mongodb_client, initialize_infrastructure, clean_test_environment):
    """Verify `get_my_usage` and `get_api_credits` return expected shapes for a seeded user."""
    from business_operations.api.v1 import business_operations as bo
    from business_operations.services.subscription_service import SubscriptionService

    # Ensure the user has a subscription and seeded quota to exercise usage/credits endpoints
    user_id = test_user_data['user_id']
    sub_svc = SubscriptionService()
    sub_svc.set_db(test_mongodb_client)
    await sub_svc.update_subscription(user_id, 'starter', monthly_quota=150, monthly_api_credits=200)

    app = FastAPI()
    app.include_router(bo.router, prefix="/api/v1/business")

    async def _fake_current_user():
        return test_user_data["user"]

    try:
        import user_management.auth.auth as auth_mod
        app.dependency_overrides[auth_mod.get_current_active_user] = _fake_current_user
    except Exception:
        pass

    async with httpx.AsyncClient(app=app, base_url="http://test") as client:
        # Call usage endpoint
        usage_resp = await client.get('/api/v1/business/usage/my-usage')
        assert usage_resp.status_code == 200, usage_resp.text
        usage_json = usage_resp.json()
        assert 'user_id' in usage_json
        assert 'usage' in usage_json

        # Call api-credits endpoint
        credits_resp = await client.get('/api/v1/business/usage/api-credits')
        assert credits_resp.status_code == 200, credits_resp.text
        credits_json = credits_resp.json()
        # Expect summary-like mapping
        assert isinstance(credits_json, dict)
        assert 'remaining' in credits_json or 'total' in credits_json or 'credits' in credits_json
