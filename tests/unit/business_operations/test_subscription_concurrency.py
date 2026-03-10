import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from business_operations.services.subscription_service import \
    SubscriptionService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_check_and_reserve_api_calls_concurrent(monkeypatch):
    # Simulate a DB where update_one first returns matched_count=0 then matched_count=1
    db = MagicMock()

    # Simulate update_one side effects for two concurrent calls
    res1 = MagicMock()
    res1.matched_count = 0
    res2 = MagicMock()
    res2.matched_count = 1

    async def update_one_side_effect(query, update, upsert=False):
        # Return res1 first call, res2 second call
        update_one_side_effect.calls += 1
        return res1 if update_one_side_effect.calls == 1 else res2

    update_one_side_effect.calls = 0

    db.quota_limits.update_one = AsyncMock(side_effect=update_one_side_effect)
    db.quota_limits.find_one = AsyncMock(
        return_value={"limit_value": 10, "current_usage": 0, "_id": "q1"}
    )
    db.subscriptions.find_one = AsyncMock(
        return_value={"user_id": "u1", "monthly_api_credits": 10, "tier": "starter"}
    )

    svc = SubscriptionService()
    svc._db = db

    # Run two concurrent reservations
    results = await asyncio.gather(
        svc.check_and_reserve_api_calls("u1", calls=1),
        svc.check_and_reserve_api_calls("u1", calls=1),
    )

    assert all(r["allowed"] for r in results)
    assert results[0]["remaining"] >= 0
    assert results[1]["remaining"] >= 0
