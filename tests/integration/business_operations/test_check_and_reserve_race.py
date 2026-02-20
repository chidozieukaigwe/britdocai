import asyncio
import time
import pytest

from business_operations.services.usage_tracking_service import UsageTrackingService
from business_operations.services.subscription_service import SubscriptionService
from business_operations.models.usage_models import UsageType

pytestmark = pytest.mark.integration


class DelayedFakeCollection:
    def __init__(self, delay=0.0):
        self.store = {}
        self.delay = delay

    async def find_one(self, query):
        await asyncio.sleep(0)
        # key normalized for quota_limits tests
        key = (query.get('user_id'), query.get('usage_type'), query.get('billing_cycle'))
        return self.store.get(key)

    async def find_one_and_update(self, query, update, return_document=None, upsert=False):
        # Simulate a realistic small delay for atomic upsert path
        if self.delay:
            await asyncio.sleep(self.delay)

        key = (query.get('user_id'), query.get('usage_type'), query.get('billing_cycle'))
        doc = self.store.get(key)
        if doc is None and upsert:
            # create base doc
            doc = {
                'user_id': query.get('user_id'),
                'usage_type': query.get('usage_type'),
                'billing_cycle': query.get('billing_cycle'),
                'current_usage': 0,
                'limit_value': 5,
                '_id': f'q-{int(time.time()*1000)}'
            }
            self.store[key] = doc
        # apply $inc if any
        if '$inc' in update and doc is not None:
            for k, v in update['$inc'].items():
                doc[k] = doc.get(k, 0) + v
        return doc

    async def update_one(self, query, update, upsert=False):
        # Simulate delay on subscription writes if configured
        if self.delay:
            await asyncio.sleep(self.delay)

        # Very small emulation of update_one result
        class Res:
            matched_count = 0

        # if updating quota_limits with conditional filter
        if '$inc' in update:
            # find by _id if present in query
            if '_id' in query:
                # find matching doc
                for k, doc in self.store.items():
                    if doc.get('_id') == query['_id']:
                        # check conditional current_usage
                        cond = query.get('current_usage')
                        if cond is None or (isinstance(cond, dict) and '$lte' in cond and doc.get('current_usage', 0) <= cond['$lte']):
                            doc['current_usage'] = doc.get('current_usage', 0) + update['$inc'].get('current_usage', 0)
                            res = Res()
                            res.matched_count = 1
                            return res
            # else treat as upsert creating doc
            if upsert:
                key = (query.get('user_id'), query.get('usage_type'), query.get('billing_cycle'))
                doc = self.store.get(key)
                if doc is None:
                    doc = {
                        'user_id': query.get('user_id'),
                        'usage_type': query.get('usage_type'),
                        'billing_cycle': query.get('billing_cycle'),
                        'current_usage': update['$inc'].get('current_usage', 0),
                        'limit_value': 5,
                        '_id': f'q-{int(time.time()*1000)}'
                    }
                    self.store[key] = doc
                    res = Res()
                    res.matched_count = 1
                    return res
        # default
        return Res()


class FakeDB:
    def __init__(self, delay_subscriptions=0.0, delay_quota=0.0):
        # subscriptions writes may be delayed to simulate race with quota initialization
        self.subscriptions = DelayedFakeCollection(delay=delay_subscriptions)
        # quota_limits is where atomic increments happen
        self.quota_limits = DelayedFakeCollection(delay=delay_quota)


class FakeDBService:
    def __init__(self, delay_subscriptions=0.02, delay_quota=0.0):
        self.database = FakeDB(delay_subscriptions=delay_subscriptions, delay_quota=delay_quota)


@pytest.mark.asyncio
async def test_subscription_upsert_during_concurrent_reservations(monkeypatch):
    """
    Simulate a subscription upsert (with write delay) occurring concurrently with many
    check_and_reserve calls. Ensure we do not over-allocate beyond the quota limit (5).
    """
    fake_svc = FakeDBService(delay_subscriptions=0.05, delay_quota=0.0)

    # Patch the global database provider used by services
    monkeypatch.setattr('ocr_engine.config.dependencies.get_database_service', lambda: fake_svc)

    user_id = 'race-user'
    usage_type = UsageType.DOCUMENT_PROCESSING

    usage_svc = UsageTrackingService()
    sub_svc = SubscriptionService()

    async def subscription_updater():
        # emulate a subscription creation/update which seeds quota_limits in the real flow
        await sub_svc.update_subscription(user_id, tier='starter', monthly_quota=5, monthly_api_credits=100)

    async def worker():
        res = await usage_svc.check_and_reserve(user_id, usage_type, 1)
        return res

    # Start subscription updater slightly delayed such that reservation calls may attempt to run while seeding happens
    updater_task = asyncio.create_task(subscription_updater())
    # start many concurrent reservation attempts
    workers = [asyncio.create_task(worker()) for _ in range(10)]

    results = await asyncio.gather(*(workers + [updater_task]))

    # first N results correspond to workers
    worker_results = results[:-1]
    allowed_count = sum(1 for r in worker_results if r.get('allowed'))

    # The quota limit is 5; we should not allow more than 5 successful reservations
    assert allowed_count <= 5, f"Allowed {allowed_count} > limit 5 (possible over-allocation)"

    # also sanity check underlying quota current_usage
    doc = await fake_svc.database.quota_limits.find_one({'user_id': user_id, 'usage_type': usage_type, 'billing_cycle': usage_svc._get_current_billing_cycle()})
    assert doc is not None
    assert doc['current_usage'] <= 5

