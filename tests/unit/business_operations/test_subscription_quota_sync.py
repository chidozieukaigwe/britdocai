import asyncio
from unittest.mock import AsyncMock, MagicMock, call

import pytest

from business_operations.models.usage_models import UsageType
from business_operations.services.subscription_service import \
    SubscriptionService


@pytest.mark.asyncio
async def test_update_subscription_upserts_quota_limits(monkeypatch):
    # Prepare a fake db with async methods
    db = MagicMock()
    db.subscriptions = MagicMock()
    db.quota_limits = MagicMock()

    db.subscriptions.update_one = AsyncMock(return_value=MagicMock())
    db.quota_limits.update_one = AsyncMock(return_value=MagicMock())

    # Patch get_database_service to return our fake db
    class FakeDBService:
        database = db

    monkeypatch.setattr(
        "business_operations.services.subscription_service.get_database_service",
        lambda: FakeDBService(),
    )

    svc = SubscriptionService()

    # Call update_subscription
    res = await svc.update_subscription(
        "user123", "starter", monthly_quota=250, monthly_api_credits=50
    )

    # Ensure subscriptions.update_one was called to upsert subscription
    assert db.subscriptions.update_one.await_count == 1

    # Check that quota_limits.update_one was called at least twice (seed and ensure update) for DOCUMENT_PROCESSING
    # and at least twice for API_CALL (seed and ensure update)
    calls = [c.args for c in db.quota_limits.update_one.await_args_list]
    # Normalize to the usage_type found in the first positional arg (filter dict)
    usage_calls = [
        call_args[0].get("usage_type")
        for call_args in calls
        if isinstance(call_args[0], dict)
    ]

    assert UsageType.DOCUMENT_PROCESSING in usage_calls
    assert UsageType.API_CALL in usage_calls

    # Ensure we didn't return None and returned a Subscription-like object
    assert hasattr(res, "user_id")
    assert res.user_id == "user123"
