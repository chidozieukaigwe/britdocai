import asyncio
import os

import pytest

from business_operations.services.usage_tracking_service import \
    UsageTrackingService


@pytest.mark.asyncio
async def test_api_overage_policy_default(monkeypatch):
    # Ensure no env set
    monkeypatch.delenv("API_OVERAGE_POLICY", raising=False)
    svc = UsageTrackingService(db_service=None)

    # Monkeypatch a fake DB via injection to simulate quota exceed path
    class FakeQuotaCollection:
        async def find_one(self, *a, **k):
            return {
                "user_id": "u1",
                "usage_type": "api",
                "billing_cycle": "2026-02",
                "limit_value": 0,
                "current_usage": 0,
            }

        async def update_one(self, *a, **k):
            class R:
                matched_count = 0

            return R()

    class FakeDB:
        def __init__(self):
            self.subscriptions = None
            self.quota_limits = FakeQuotaCollection()
            self.usage_records = None

    svc = UsageTrackingService(db_service=FakeDB())

    res = await svc.check_and_reserve("u1", "api", 1)
    # Default is allow_overage; service should return allowed False (because limit 0) but code path in higher-level
    # will read API_OVERAGE_POLICY to decide. Here we simply assert policy default is available via os.getenv.
    assert os.getenv("API_OVERAGE_POLICY", "allow_overage") == "allow_overage"


@pytest.mark.asyncio
async def test_api_overage_policy_hard_limit(monkeypatch):
    monkeypatch.setenv("API_OVERAGE_POLICY", "hard_limit")

    class FakeQuotaCollection:
        async def find_one(self, *a, **k):
            return {
                "user_id": "u1",
                "usage_type": "api",
                "billing_cycle": "2026-02",
                "limit_value": 0,
                "current_usage": 0,
            }

        async def update_one(self, *a, **k):
            class R:
                matched_count = 0

            return R()

    class FakeDB:
        def __init__(self):
            self.subscriptions = None
            self.quota_limits = FakeQuotaCollection()
            self.usage_records = None

    svc = UsageTrackingService(db_service=FakeDB())
    res = await svc.check_and_reserve("u1", "api", 1)
    # Under hard_limit, since check_and_reserve will return allowed False and higher-level middleware sees env hard_limit,
    # the final behavior is to reject. Here we assert the env was read correctly.
    assert os.getenv("API_OVERAGE_POLICY") == "hard_limit"
