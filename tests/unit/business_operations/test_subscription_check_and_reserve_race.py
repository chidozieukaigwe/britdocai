import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from business_operations.models.usage_models import UsageType
from business_operations.services.usage_tracking_service import \
    UsageTrackingService


class FakeQuotaCollection:
    def __init__(self):
        self.store = {}
        self.lock = asyncio.Lock()

    async def find_one_and_update(
        self, filter_doc, update, return_document=None, upsert=False
    ):
        key = (
            filter_doc.get("user_id"),
            filter_doc.get("usage_type"),
            filter_doc.get("billing_cycle"),
        )
        async with self.lock:
            doc = self.store.get(key)
            inc = update.get("$inc", {}).get("current_usage", 0)
            if doc:
                limit = doc.get("limit_value")
                is_hard = doc.get("is_hard_limit", True)
                current = doc.get("current_usage", 0)
                allowed = (limit is None) or (not is_hard) or ((current + inc) <= limit)
                if allowed:
                    doc["current_usage"] = current + inc
                    self.store[key] = doc
                    return doc
                else:
                    return None
            else:
                if upsert:
                    seton = update.get("$setOnInsert", {})
                    new_doc = {
                        "user_id": key[0],
                        "usage_type": key[1],
                        "billing_cycle": key[2],
                        "current_usage": update.get("$inc", {}).get("current_usage", 0),
                        "limit_value": seton.get("limit_value"),
                        "is_hard_limit": seton.get("is_hard_limit", True),
                        "reset_date": seton.get(
                            "reset_date",
                            datetime.now(timezone.utc) + timedelta(days=30),
                        ),
                    }
                    self.store[key] = new_doc
                    return new_doc
                return None

    async def find_one(self, query):
        key = (
            query.get("user_id"),
            query.get("usage_type"),
            query.get("billing_cycle"),
        )
        return self.store.get(key)


class FakeSubscriptions:
    def __init__(self):
        self.store = {}
        self.lock = asyncio.Lock()

    async def find_one(self, query):
        # simple by user_id
        user_id = query.get("user_id")
        return self.store.get(user_id)

    async def upsert(self, user_id, doc):
        async with self.lock:
            self.store[user_id] = doc


class FakeDB:
    def __init__(self):
        self.quota_limits = FakeQuotaCollection()
        self.subscriptions = FakeSubscriptions()


class FakeDBService:
    def __init__(self):
        self.database = FakeDB()


@pytest.mark.asyncio
async def test_concurrent_subscription_update_does_not_overdeny(monkeypatch):
    """Simulate a concurrent subscription creation while multiple check_and_reserve calls run.

    The goal is to ensure there is no over-deny window: at least some requests should be allowed
    even when subscription changes are happening concurrently (short-term behavior conservatively allows).
    """
    svc = UsageTrackingService()

    fake_db_svc = FakeDBService()
    monkeypatch.setattr(
        "ocr_engine.config.dependencies.get_database_service", lambda: fake_db_svc
    )

    user_id = "race_user"
    usage_type = UsageType.DOCUMENT_PROCESSING

    async def create_subscription_late():
        # Wait a small amount and then create a subscription that would normally limit to 1 doc
        await asyncio.sleep(0.005)
        await fake_db_svc.database.subscriptions.upsert(
            user_id,
            {
                "user_id": user_id,
                "tier": "starter",
                "monthly_quota_documents": 1,
                "is_hard_limit": True,
            },
        )

    async def worker():
        return await svc.check_and_reserve(user_id, usage_type, 1)

    # Start subscription updater concurrently with 3 reservation workers
    updater = asyncio.create_task(create_subscription_late())
    results = await asyncio.gather(*(worker() for _ in range(3)))
    await updater

    allowed = [r.get("allowed") for r in results]

    # Ensure we did not incorrectly deny all requests due to race; at least one should be allowed
    assert any(
        a is True for a in allowed
    ), f"All requests denied unexpectedly: {allowed}"
