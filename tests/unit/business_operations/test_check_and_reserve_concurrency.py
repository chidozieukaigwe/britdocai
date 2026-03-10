import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from business_operations.models.usage_models import UsageType
from business_operations.services.usage_tracking_service import \
    UsageTrackingService


class FakeCollection:
    def __init__(self):
        # store quota document keyed by (user_id, usage_type, billing_cycle)
        self.store = {}
        self.lock = asyncio.Lock()

    async def find_one_and_update(
        self, filter_doc, update, return_document=None, upsert=False
    ):
        # Very small simulation of atomic Mongo find_one_and_update
        key = (
            filter_doc.get("user_id"),
            filter_doc.get("usage_type"),
            filter_doc.get("billing_cycle"),
        )
        async with self.lock:
            doc = self.store.get(key)
            # Evaluate $or conditions in filter simplistically: allow if limit_value None or is_hard_limit False or current_usage + inc <= limit_value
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
                    # create with provided setOnInsert values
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


class FakeDB:
    def __init__(self):
        self.quota_limits = FakeCollection()
        # Provide subscriptions collection for fallback subscription lookup
        self.subscriptions = FakeCollection()


class FakeDBService:
    def __init__(self):
        self.database = FakeDB()


@pytest.mark.asyncio
async def test_check_and_reserve_concurrent_upsert(monkeypatch):
    svc = UsageTrackingService()

    # Construct fake db service and patch get_database_service
    fake_db_svc = FakeDBService()
    monkeypatch.setattr(
        "ocr_engine.config.dependencies.get_database_service", lambda: fake_db_svc
    )

    user_id = "user_concurrent"
    usage_type = UsageType.DOCUMENT_PROCESSING

    async def worker():
        return await svc.check_and_reserve(user_id, usage_type, 1)

    # Run 5 concurrent reservations: with upsert they should create a single doc and increment to 5
    results = await asyncio.gather(*(worker() for _ in range(5)))
    allowed = [r.get("allowed") for r in results]
    assert all(a is True for a in allowed)

    doc = await fake_db_svc.database.quota_limits.find_one(
        {
            "user_id": user_id,
            "usage_type": usage_type,
            "billing_cycle": svc._get_current_billing_cycle(),
        }
    )
    assert doc["current_usage"] == 5
