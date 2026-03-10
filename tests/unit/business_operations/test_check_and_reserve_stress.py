import asyncio

import pytest

from business_operations.models.usage_models import UsageType
from business_operations.services.subscription_service import \
    SubscriptionService


class FakeCollection:
    def __init__(self):
        self._store = {}
        self._lock = asyncio.Lock()

    async def insert_one(self, doc):
        async with self._lock:
            _id = len(self._store) + 1
            doc["_id"] = _id
            key = doc.get("user_id") or _id
            self._store[key] = doc

            class Res:
                pass

            res = Res()
            res.inserted_id = _id
            return res

    async def update_one(self, query, update, upsert=False):
        async with self._lock:
            # Very small subset semantics supporting the test patterns used in SubscriptionService
            # Identify key for quota_limits: (user_id, usage_type, billing_cycle)
            user_id = query.get("user_id")
            usage_type = query.get("usage_type")
            billing_cycle = query.get("billing_cycle")
            key = (user_id, usage_type, billing_cycle)

            # Helper result object
            class Result:
                def __init__(self):
                    self.matched_count = 0
                    self.upserted_id = None
                    self.modified_count = 0

            res = Result()

            # If exists
            doc = self._store.get(key)
            if doc is not None:
                # Check condition for current_usage $lte semantics if present
                if "current_usage" in query and isinstance(
                    query["current_usage"], dict
                ):
                    # Query used in check_and_reserve: {'current_usage': {'$lte': limit - documents}}
                    cond = query["current_usage"]
                    # We only support $lte
                    limit_val = None
                    if "$lte" in cond:
                        threshold = cond["$lte"]
                        if doc.get("current_usage", 0) <= threshold:
                            # Apply $inc if present
                            inc = update.get("$inc", {})
                            if "current_usage" in inc:
                                doc["current_usage"] = (
                                    doc.get("current_usage", 0) + inc["current_usage"]
                                )
                                res.matched_count = 1
                                res.modified_count = 1
                                self._store[key] = doc
                                return res
                    # Not matched
                    return res
                else:
                    # Generic update: apply $set or $inc
                    inc = update.get("$inc", {})
                    if inc:
                        for k, v in inc.items():
                            doc[k] = doc.get(k, 0) + v
                        res.matched_count = 1
                        res.modified_count = 1
                        self._store[key] = doc
                        return res
                    set_on_insert = update.get("$setOnInsert")
                    if set_on_insert:
                        # Nothing to do for existing doc
                        res.matched_count = 1
                        return res
                    return res

            # Not exists
            if upsert:
                # Build a new doc from $setOnInsert and apply $inc if present
                new_doc = {}
                set_on_insert = update.get("$setOnInsert", {})
                # Flatten UsageType to value if present
                new_doc.update(set_on_insert)
                # Ensure keys
                new_doc["user_id"] = user_id
                new_doc["usage_type"] = usage_type
                new_doc["billing_cycle"] = billing_cycle
                # Apply $inc
                inc = update.get("$inc", {})
                if "current_usage" in inc:
                    new_doc["current_usage"] = inc["current_usage"]
                else:
                    new_doc.setdefault("current_usage", 0)
                new_id = len(self._store) + 1
                new_doc["_id"] = new_id
                self._store[key] = new_doc
                res.upserted_id = new_id
                return res

            return res

    async def find_one(self, query):
        async with self._lock:
            # Lookup by (user_id, usage_type, billing_cycle)
            user_id = query.get("user_id")
            usage_type = query.get("usage_type")
            billing_cycle = query.get("billing_cycle")
            if user_id and usage_type and billing_cycle:
                key = (user_id, usage_type, billing_cycle)
                return self._store.get(key)
            # fallback: find by user_id only (for subscriptions)
            user_key = query.get("user_id")
            if user_key:
                # subscriptions stored keyed by user_id
                return self._store.get(user_key)
            return None


class FakeDB:
    def __init__(self):
        self.subscriptions = FakeCollection()
        self.quota_limits = FakeCollection()


@pytest.mark.asyncio
async def test_concurrent_check_and_reserve_does_not_overallocate():
    fake_db = FakeDB()
    svc = SubscriptionService(db=fake_db)
    user_id = "stress-user-1"

    # Create subscription with a small hard limit
    await svc.create_subscription(
        user_id, tier="starter", monthly_quota=5, monthly_api_credits=100
    )

    # Run 10 concurrent reservations of 1 document each
    async def try_reserve(i):
        res = await svc.check_and_reserve(user_id, documents=1)
        return res

    coros = [try_reserve(i) for i in range(10)]
    results = await asyncio.gather(*coros)

    allowed_count = sum(1 for r in results if r.get("allowed"))
    denied_count = sum(1 for r in results if not r.get("allowed"))

    # We had a limit of 5 documents, so at most 5 should be allowed
    assert allowed_count <= 5
    assert allowed_count + denied_count == 10
