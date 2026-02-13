import pytest
import asyncio
from datetime import datetime, timedelta
from jose import jwt

import pytest_asyncio

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_admin_topup_credits(test_mongodb_client, initialize_infrastructure):
    # Create admin user directly
    from user_management.services.user_service import UserService
    from ocr_engine.config.factory import get_config
    from app.main import app
    import httpx

    admin_doc = {
        "email": f"admin_{datetime.now().timestamp()}@example.com",
        "full_name": "Admin User",
        "company": "TestCo",
        "role": "ADMIN",
        "hashed_password": UserService()._hash_password("AdminPass123!"),
        "status": "ACTIVE",
        "email_verified": True,
        "created_at": datetime.now(),
        "updated_at": datetime.now()
    }

    res = await test_mongodb_client.users.insert_one(admin_doc)
    admin_id = str(res.inserted_id)

    # Create target user
    target_doc = {
        "email": f"target_{datetime.now().timestamp()}@example.com",
        "full_name": "Target User",
        "company": "TestCo",
        "role": "END_USER",
        "hashed_password": UserService()._hash_password("UserPass123!"),
        "status": "ACTIVE",
        "email_verified": True,
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
        "monthly_api_credits": 0
    }
    tres = await test_mongodb_client.users.insert_one(target_doc)
    target_id = str(tres.inserted_id)

    # Create subscription for target
    await test_mongodb_client.subscriptions.insert_one({
        "user_id": target_id,
        "tier": "free",
        "monthly_quota_documents": 100,
        "monthly_api_credits": 0
    })

    # Create JWT token for admin
    config = get_config()
    payload = {"sub": admin_id, "type": "access", "exp": datetime.now() + timedelta(hours=1)}
    admin_token = jwt.encode(payload, config.secret_key, algorithm=(config.api.algorithm if hasattr(config.api, 'algorithm') else 'HS256'))

    headers = {
        "Authorization": f"Bearer {admin_token}",
        "X-INTERNAL-TOKEN": ("your_internal_api_token_here" if not config.is_testing() else (config.env_vars.get('INTERNAL_API_TOKEN') if hasattr(config, 'env_vars') else "your_internal_api_token_here"))
    }

    async with httpx.AsyncClient(app=app, base_url="http://test", headers=headers) as client:
        resp = await client.post('/api/v1/business/internal/credits/topup', json={"user_id": target_id, "credits": 10})
        assert resp.status_code == 200

    # Verify subscription updated
    sub = await test_mongodb_client.subscriptions.find_one({"user_id": target_id})
    assert sub is not None
    assert sub.get('monthly_api_credits', 0) >= 10

