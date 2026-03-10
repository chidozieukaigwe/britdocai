from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from business_operations.api.v1.business_operations import get_api_credits

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_get_api_credits_endpoint(monkeypatch):
    # Prepare fake current_user
    user = MagicMock()
    user.id = "user123"

    # Prepare fake subscription service
    fake_sub_svc = MagicMock()
    fake_sub_svc.get_api_credits = AsyncMock(
        return_value={
            "user_id": "user123",
            "tier": "starter",
            "billing_cycle": "2026-02",
            "monthly_api_credits": 500,
            "current_usage": 10,
            "remaining": 490,
        }
    )

    # Call the endpoint function directly
    res = await get_api_credits(current_user=user, subscription_service=fake_sub_svc)
    assert res["user_id"] == "user123"
    assert res["remaining"] == 490
