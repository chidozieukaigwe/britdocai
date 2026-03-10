import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.middleware import auth_middleware

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_attach_subscription_loaders_and_load(monkeypatch):
    # Fake subscription service to return a dict-like subscription
    fake_sub = {"tier": "starter", "user_id": "u1"}

    class FakeSubSvc:
        async def get_subscription(self, user_id: str):
            await asyncio.sleep(0)
            return fake_sub

    user = SimpleNamespace(id="u1")

    # Patch import inside _attach_subscription_loaders to use our FakeSubSvc
    with patch(
        "business_operations.services.subscription_service.SubscriptionService",
        new=FakeSubSvc,
    ):
        await auth_middleware._attach_subscription_loaders(user)

        # Ensure methods attached
        assert hasattr(user, "load_subscription")
        assert hasattr(user, "resolve_tier")

        # Call load_subscription and verify subscription and tier set
        sub = await user.load_subscription()
        assert sub is not None
        assert getattr(user, "subscription") == fake_sub
        assert getattr(user, "tier") == "starter"


@pytest.mark.asyncio
async def test_resolve_tier_attached(monkeypatch):
    user = SimpleNamespace(id="u2")

    async def fake_get_subscription(uid):
        await asyncio.sleep(0)
        return {"tier": "Business"}

    class FakeSubSvc:
        async def get_subscription(self, user_id: str):
            return await fake_get_subscription(user_id)

    with patch(
        "business_operations.services.subscription_service.SubscriptionService",
        new=FakeSubSvc,
    ):
        await auth_middleware._attach_subscription_loaders(user)
        tier = await user.resolve_tier()
        assert tier == "business"
