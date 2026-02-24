import pytest
import asyncio
from unittest.mock import AsyncMock, Mock

from business_operations.services.tier_resolver import resolve_user_tier

pytestmark = pytest.mark.unit


class FakeUser:
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)


class FakeSubSvc:
    def __init__(self, result=None):
        self._result = result

    async def get_subscription(self, user_id: str):
        await asyncio.sleep(0)
        return self._result


@pytest.mark.asyncio
async def test_resolve_user_tier_direct_attribute():
    user = FakeUser(tier="Professional")
    tier = await resolve_user_tier(user)
    assert tier == "professional"


@pytest.mark.asyncio
async def test_resolve_user_tier_subscription_dict():
    user = FakeUser(subscription={"tier": "Starter"})
    tier = await resolve_user_tier(user)
    assert tier == "starter"


@pytest.mark.asyncio
async def test_resolve_user_tier_metadata_dict():
    user = FakeUser(metadata={"tier": "Business"})
    tier = await resolve_user_tier(user)
    assert tier == "business"


@pytest.mark.asyncio
async def test_resolve_user_tier_fallback_calls_service():
    user = FakeUser(id="u1")
    svc = FakeSubSvc(result={"tier": "free"})
    tier = await resolve_user_tier(user, subscription_service=svc)
    assert tier == "free"


@pytest.mark.asyncio
async def test_resolve_user_tier_none_user():
    tier = await resolve_user_tier(None)
    assert tier is None

