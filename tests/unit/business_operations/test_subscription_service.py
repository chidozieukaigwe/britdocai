import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import business_operations.services.subscription_service as submod
from business_operations.services.subscription_service import \
    SubscriptionService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_check_and_reserve_allowed(monkeypatch):
    # Mock db and quota_limits collection
    fake_db = MagicMock()
    fake_quota = {}

    # Mock find_one and update_one behaviors
    async def fake_find_one(query):
        return None

    async def fake_update_one(query, update, upsert=False):
        class Res:
            matched_count = 1

        return Res()

    fake_db.quota_limits.find_one = AsyncMock(side_effect=fake_find_one)
    fake_db.quota_limits.update_one = AsyncMock(side_effect=fake_update_one)
    fake_db.subscriptions.find_one = AsyncMock(
        return_value={
            "user_id": "user1",
            "tier": "starter",
            "monthly_quota_documents": 500,
        }
    )

    with patch(
        "business_operations.services.subscription_service.get_database_service"
    ) as get_db:
        get_db.return_value.database = fake_db

        svc = SubscriptionService()
        # Should not raise
        result = await svc.check_and_reserve("user1", documents=1)
        assert isinstance(result, dict)
        assert "allowed" in result


@pytest.mark.asyncio
async def test_check_and_reserve_block_free(monkeypatch):
    fake_db = MagicMock()

    async def fake_find_one(query):
        # Simulate quota record that is at limit
        return {
            "user_id": "user_free",
            "usage_type": "document_processing",
            "billing_cycle": "2026-02",
            "current_usage": 100,
            "limit_value": 100,
        }

    async def fake_update_one(query, update, upsert=False):
        class Res:
            matched_count = 0

        return Res()

    fake_db.quota_limits.find_one = AsyncMock(side_effect=fake_find_one)
    fake_db.quota_limits.update_one = AsyncMock(side_effect=fake_update_one)
    fake_db.subscriptions.find_one = AsyncMock(
        return_value={
            "user_id": "user_free",
            "tier": "free",
            "monthly_quota_documents": 100,
        }
    )

    with patch(
        "business_operations.services.subscription_service.get_database_service"
    ) as get_db:
        get_db.return_value.database = fake_db

        svc = SubscriptionService()
        result = await svc.check_and_reserve("user_free", documents=1)
        assert result["allowed"] is False
        assert result["tier"] == "free"


@pytest.mark.asyncio
async def test_update_subscription_upserts_quota_limits(monkeypatch):
    fake_db = MagicMock()

    fake_db.subscriptions.update_one = AsyncMock(return_value=None)
    fake_db.quota_limits.update_one = AsyncMock(return_value=None)

    with patch(
        "business_operations.services.subscription_service.get_database_service"
    ) as get_db:
        get_db.return_value.database = fake_db

        svc = SubscriptionService()
        result = await svc.update_subscription(
            "user123", tier="starter", monthly_quota=200, monthly_api_credits=300
        )

    fake_db.subscriptions.update_one.assert_awaited_once()
    assert fake_db.quota_limits.update_one.await_count == 2
    assert isinstance(result, submod.Subscription)
