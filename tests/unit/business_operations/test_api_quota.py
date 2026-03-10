from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from business_operations.models.usage_models import UsageType
from business_operations.services.subscription_service import \
    SubscriptionService
from business_operations.services.usage_tracking_service import \
    UsageTrackingService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_check_and_reserve_api_calls_allowed(monkeypatch):
    db = MagicMock()
    # Simulate quota_limits.update_one result object
    result = MagicMock()
    result.matched_count = 1
    db.quota_limits.update_one = AsyncMock(return_value=result)
    # Simulate find_one returning quota doc
    db.quota_limits.find_one = AsyncMock(
        return_value={"limit_value": 100, "current_usage": 0}
    )
    db.subscriptions.find_one = AsyncMock(
        return_value={"user_id": "u1", "monthly_api_credits": 100, "tier": "starter"}
    )

    svc = SubscriptionService()
    svc._db = db

    res = await svc.check_and_reserve_api_calls("u1", calls=1)
    assert res["allowed"] is True


@pytest.mark.asyncio
async def test_check_and_reserve_api_calls_denied(monkeypatch):
    db = MagicMock()
    # Simulate update_one matched_count 0 and existing quota heavy
    res_obj = MagicMock()
    res_obj.matched_count = 0
    # Ensure upserted_id behaves like Motor UpdateResult when no upsert occurred
    res_obj.upserted_id = None
    db.quota_limits.update_one = AsyncMock(return_value=res_obj)
    db.quota_limits.find_one = AsyncMock(
        return_value={"limit_value": 1, "current_usage": 1, "_id": "q1"}
    )
    db.subscriptions.find_one = AsyncMock(
        return_value={"user_id": "u1", "monthly_api_credits": 1, "tier": "free"}
    )

    svc = SubscriptionService()
    svc._db = db

    res = await svc.check_and_reserve_api_calls("u1", calls=1)
    assert res["allowed"] is False


@pytest.mark.asyncio
async def test_record_api_call_allow_overage(monkeypatch):
    # Patch subscription service to return not allowed and ensure overage path is invoked
    uts = UsageTrackingService()
    fake_usage = MagicMock()
    # Patch UsageTrackingService.track_usage to return a fake usage record
    with patch.object(
        UsageTrackingService, "track_usage", AsyncMock(return_value=fake_usage)
    ):
        with patch(
            "business_operations.services.subscription_service.SubscriptionService.check_and_reserve_api_calls",
            new_callable=AsyncMock,
        ) as mock_reserve:
            # reserve not allowed
            mock_reserve.return_value = {"allowed": False}
            monkeypatch.setenv("API_OVERAGE_POLICY", "allow_overage")
            # Patch record_overage to avoid DB calls
            with patch(
                "business_operations.services.subscription_service.SubscriptionService.record_overage",
                new_callable=AsyncMock,
            ) as mock_overage:
                res = await uts.record_api_call("user1", route="/test")
                assert res is not None
                mock_overage.assert_awaited()


@pytest.mark.asyncio
async def test_record_api_call_hard_limit(monkeypatch):
    uts = UsageTrackingService()
    with patch(
        "business_operations.services.subscription_service.SubscriptionService.check_and_reserve_api_calls",
        new_callable=AsyncMock,
    ) as mock_reserve:
        mock_reserve.return_value = {"allowed": False}
        monkeypatch.setenv("API_OVERAGE_POLICY", "hard_limit")
        res = await uts.record_api_call("user1", route="/test")
        assert res is None
