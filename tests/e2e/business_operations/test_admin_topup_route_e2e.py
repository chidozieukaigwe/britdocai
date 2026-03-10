import asyncio
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_admin_topup_route_http(
    test_mongodb_client, initialize_infrastructure, monkeypatch
):
    # Import the admin router
    from business_operations.api.v1 import admin_billing
    from user_management.models.user_models import UserDB

    # Create a small FastAPI app and include the admin router
    app = FastAPI()
    app.include_router(admin_billing.router, prefix="/api/v1/business")

    # Override dependency: get_current_user to always return an admin user
    async def fake_get_current_user():
        user = SimpleNamespace()
        user.id = "admin_test"
        user.role = SimpleNamespace(value="ADMIN")
        return user

    app.dependency_overrides[admin_billing.get_current_user] = (
        fake_get_current_user
        if hasattr(admin_billing, "get_current_user")
        else fake_get_current_user
    )

    # Ensure INTERNAL_API_TOKEN expected header value for this test only.
    monkeypatch.setenv("INTERNAL_API_TOKEN", "your_internal_api_token_here")
    headers = {"X-INTERNAL-TOKEN": "your_internal_api_token_here"}

    # Create target user and subscription in test DB
    target_doc = {
        "email": f"route_target@example.com",
        "full_name": "Route Target",
        "company": "TestCo",
        "role": "END_USER",
        "status": "ACTIVE",
        "email_verified": True,
    }
    tres = await test_mongodb_client.users.insert_one(target_doc)
    target_id = str(tres.inserted_id)

    await test_mongodb_client.subscriptions.insert_one(
        {
            "user_id": target_id,
            "tier": "free",
            "monthly_quota_documents": 100,
            "monthly_api_credits": 0,
        }
    )

    async with httpx.AsyncClient(
        app=app, base_url="http://test", headers=headers
    ) as client:
        # Post to the router-registered path (/credits/topup) under the included prefix
        resp = await client.post(
            "/api/v1/business/credits/topup", json={"user_id": target_id, "credits": 5}
        )
        assert resp.status_code == 200

    sub = await test_mongodb_client.subscriptions.find_one({"user_id": target_id})
    assert sub.get("monthly_api_credits", 0) >= 5
