import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
import pytest_asyncio
from jose import jwt

from ocr_engine.utils.secrets import read_secret

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_admin_topup_credits(test_mongodb_client, initialize_infrastructure):
    # Create admin user directly
    from business_operations.api.v1.admin_billing import (TopUpRequest,
                                                          topup_credits)
    from ocr_engine.config.factory import get_config
    from user_management.auth.auth import get_password_hash

    admin_doc = {
        "email": f"admin_{datetime.now().timestamp()}@example.com",
        "full_name": "Admin User",
        "company": "TestCo",
        "role": "ADMIN",
        "hashed_password": get_password_hash("AdminPass123!"),
        "status": "ACTIVE",
        "email_verified": True,
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
    }

    res = await test_mongodb_client.users.insert_one(admin_doc)
    admin_id = str(res.inserted_id)

    # Create target user
    target_doc = {
        "email": f"target_{datetime.now().timestamp()}@example.com",
        "full_name": "Target User",
        "company": "TestCo",
        "role": "END_USER",
        "hashed_password": get_password_hash("UserPass123!"),
        "status": "ACTIVE",
        "email_verified": True,
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
        "monthly_api_credits": 0,
    }
    tres = await test_mongodb_client.users.insert_one(target_doc)
    target_id = str(tres.inserted_id)

    # Create subscription for target
    await test_mongodb_client.subscriptions.insert_one(
        {
            "user_id": target_id,
            "tier": "free",
            "monthly_quota_documents": 100,
            "monthly_api_credits": 0,
        }
    )

    # Create a fake current_user object expected by the endpoint
    fake_current_user = SimpleNamespace()
    fake_current_user.role = SimpleNamespace(value="ADMIN")
    fake_current_user.id = admin_id

    # Create TopUpRequest and call the function directly
    req = TopUpRequest(user_id=target_id, credits=10)

    # Call directly (bypass routing and headers). Pass the internal token from
    # the docker-compose test environment so the authorization check succeeds.
    token = read_secret("internal_api_token") or __import__("os").getenv(
        "INTERNAL_API_TOKEN"
    )
    res = await topup_credits(
        request=req, current_user=fake_current_user, internal_token=token
    )
    assert res.get("status") == "ok"

    # Verify subscription updated
    sub = await test_mongodb_client.subscriptions.find_one({"user_id": target_id})
    assert sub is not None
    assert sub.get("monthly_api_credits", 0) >= 10
