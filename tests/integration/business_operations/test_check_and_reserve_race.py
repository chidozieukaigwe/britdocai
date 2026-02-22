import asyncio
import time
import pytest

from business_operations.services.usage_tracking_service import UsageTrackingService
from business_operations.services.subscription_service import SubscriptionService
from business_operations.models.usage_models import UsageType

pytestmark = pytest.mark.integration


class DelayedFakeCollection:
    def __init__(self, delay=0.0, tx_lock=None):
        # store used for quota-like collections keyed by (user_id, usage_type, billing_cycle)
        self.store = {}
        # separate store for simple collections like 'subscriptions' keyed by user_id
        self.sub_store = {}
        self.delay = delay
        # Lock to simulate DB-level atomicity for upsert/create operations
        import asyncio as _asyncio
        self._lock = _asyncio.Lock()
        # optional transaction lock shared across collections (from FakeDB)
        self._tx_lock = tx_lock

    async def find_one(self, query, **kwargs):
        await asyncio.sleep(0)
        # If query targets quota-like documents use the triple key
        if 'usage_type' in query or 'billing_cycle' in query:
            key = (query.get('user_id'), query.get('usage_type'), query.get('billing_cycle'))
            return self.store.get(key)
        # Otherwise treat as a subscription-style lookup by user_id
        if 'user_id' in query:
            return self.sub_store.get(query.get('user_id'))
        return None

    async def find_one_and_update(self, query, update, return_document=None, upsert=False, **kwargs):
        # Simulate a realistic small delay for atomic upsert path
        if self.delay:
            await asyncio.sleep(self.delay)

        # If this is a quota_limits-like update
        if 'usage_type' in query or 'billing_cycle' in query:
            key = (query.get('user_id'), query.get('usage_type'), query.get('billing_cycle'))
            doc = self.store.get(key)
            if doc is None and upsert:
                # Create base doc under lock to simulate DB uniqueness/atomicity
                async with self._lock:
                    # Re-check after acquiring lock
                    doc = self.store.get(key)
                    if doc is None:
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

        # Subscription-style find_one_and_update (support $set and upsert)
        if 'user_id' in query:
            uid = query.get('user_id')
            doc = self.sub_store.get(uid)
            if doc is None and upsert:
                # create from $set or $setOnInsert
                base = {}
                if '$set' in update:
                    base.update(update.get('$set', {}))
                if '$setOnInsert' in update:
                    base.update(update.get('$setOnInsert', {}))
                base['user_id'] = uid
                self.sub_store[uid] = base
                return base
            # apply $set updates
            if doc is not None and '$set' in update:
                doc.update(update.get('$set', {}))
                return doc
            return doc

    async def update_one(self, query, update, upsert=False, **kwargs):
        # Simulate delay on subscription writes if configured
        if self.delay:
            await asyncio.sleep(self.delay)

        # Very small emulation of update_one result
        class Res:
            matched_count = 0

        # Helper to evaluate a single clause against a doc (for $or simulation)
        def _clause_matches(clause, doc):
            # clause can be a simple equality or a dict like {'current_usage': {'$lte': N}}
            if 'current_usage' in clause:
                cond = clause['current_usage']
                if isinstance(cond, dict) and '$lte' in cond:
                    return doc.get('current_usage', 0) <= cond['$lte']
                return doc.get('current_usage', 0) == cond
            if 'limit_value' in clause:
                return doc.get('limit_value') == clause['limit_value']
            if 'is_hard_limit' in clause:
                return doc.get('is_hard_limit', True) == clause['is_hard_limit']
            # fallback: no match
            return False

        # if updating quota_limits with conditional filter
        if '$inc' in update and ('usage_type' in query or 'billing_cycle' in query):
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
            else:
                # If no _id provided, match by key and increment atomically if exists
                key = (query.get('user_id'), query.get('usage_type'), query.get('billing_cycle'))
                doc = self.store.get(key)
                if doc is not None:
                    # Evaluate $or clauses from query if present to decide if match should occur
                    or_clauses = query.get('$or')
                    allow_increment = True
                    if or_clauses:
                        allow_increment = False
                        for clause in or_clauses:
                            if _clause_matches(clause, doc):
                                allow_increment = True
                                break
                    # If no $or, default to allow
                    if allow_increment:
                        doc['current_usage'] = doc.get('current_usage', 0) + update['$inc'].get('current_usage', 0)
                        res = Res()
                        res.matched_count = 1
                        return res
            # else treat as upsert creating doc
            if upsert:
                key = (query.get('user_id'), query.get('usage_type'), query.get('billing_cycle'))
                # Ensure creation is atomic to simulate unique index behavior
                async with self._lock:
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
        # Handle quota_limits $set or $setOnInsert upserts (used by subscription seeding)
        if ('usage_type' in query or 'billing_cycle' in query) and (('$set' in update) or ('$setOnInsert' in update)):
            # Upsert into self.store
            key = (query.get('user_id'), query.get('usage_type'), query.get('billing_cycle'))
            doc = self.store.get(key)
            if doc is None and upsert:
                # Build doc from $setOnInsert or $set under lock
                async with self._lock:
                    doc = self.store.get(key)
                    if doc is None:
                        base = {}
                        if '$setOnInsert' in update:
                            base.update(update.get('$setOnInsert', {}))
                        if '$set' in update:
                            base.update(update.get('$set', {}))
                        base['user_id'] = query.get('user_id')
                        base['usage_type'] = query.get('usage_type')
                        # ensure current_usage exists
                        base.setdefault('current_usage', 0)
                        base.setdefault('limit_value', 5)
                        base.setdefault('_id', f'q-{int(time.time()*1000)}')
                        self.store[key] = base
                        res = Res()
                        res.matched_count = 1
                        return res
            if doc is not None and '$set' in update:
                doc.update(update.get('$set', {}))
                res = Res()
                res.matched_count = 1
                return res
        # Handle subscription-style $set upserts/updates
        if 'user_id' in query and ('$set' in update or upsert):
            uid = query.get('user_id')
            doc = self.sub_store.get(uid)
            if doc is None and upsert:
                # create new subscription doc from $set
                doc = update.get('$set', {}).copy()
                doc['user_id'] = uid
                self.sub_store[uid] = doc
                res = Res()
                res.matched_count = 1
                return res
            if doc is not None and '$set' in update:
                doc.update(update.get('$set', {}))
                res = Res()
                res.matched_count = 1
                return res
        # default
        return Res()


class FakeDB:
    def __init__(self, delay_subscriptions=0.0, delay_quota=0.0):
        # subscriptions writes may be delayed to simulate race with quota initialization
        # shared transaction lock to simulate DB transactional isolation
        self._tx_lock = asyncio.Lock()
        self.subscriptions = DelayedFakeCollection(delay=delay_subscriptions, tx_lock=self._tx_lock)
        # quota_limits is where atomic increments happen
        self.quota_limits = DelayedFakeCollection(delay=delay_quota, tx_lock=self._tx_lock)


class FakeClient:
    def __init__(self, db: FakeDB):
        self._db = db

    # start_session returns an async context manager that yields a FakeSession
    def start_session(self):
        return FakeSession(self._db)


class FakeSession:
    def __init__(self, db: FakeDB):
        self._db = db
        self._entered = False

    async def __aenter__(self):
        # returning self so session can be passed to DB calls (ignored by fake methods)
        self._entered = True
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self._entered = False
        return False

    # Provide start_transaction which is an async context manager that acquires the DB tx lock
    def start_transaction(self):
        return FakeTransaction(self._db._tx_lock)


class FakeTransaction:
    def __init__(self, lock: asyncio.Lock):
        self._lock = lock

    async def __aenter__(self):
        # Acquire global tx lock to simulate transactional isolation across collections
        await self._lock.acquire()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        # Release the lock
        try:
            self._lock.release()
        except RuntimeError:
            pass
        return False


class FakeDBService:
    def __init__(self, delay_subscriptions=0.02, delay_quota=0.0):
        self.database = FakeDB(delay_subscriptions=delay_subscriptions, delay_quota=delay_quota)
        # attach a fake client that can start sessions/transactions
        self.database.client = FakeClient(self.database)


@pytest.mark.asyncio
async def test_subscription_upsert_during_concurrent_reservations(monkeypatch, test_mongodb_client):
    """
    Simulate a subscription upsert (with write delay) occurring concurrently with many
    check_and_reserve calls. Ensure we do not over-allocate beyond the quota limit (5).
    This integration variant uses the real test MongoDB fixture `test_mongodb_client`.
    """
    # Use real MongoDB provided by fixture
    db = test_mongodb_client

    class DbSvc:
        def __init__(self, database):
            self.database = database
            # expose client for compatibility
            self.client = getattr(database, 'client', None)

    real_svc = DbSvc(db)

    # Patch the global database provider used by services to return our test DB service
    # Patch the wrapper used by SubscriptionService so calls to get the DB return our test DB service
    monkeypatch.setattr('business_operations.services.subscription_service.get_database_service', lambda: real_svc)
    # Also patch UsageTrackingService module-level provider so usage service uses the same test DB
    # usage_tracking_service imports get_database_service directly from ocr_engine.config.dependencies,
    # so patch the central provider so all modules receive the test DB service.
    monkeypatch.setattr('ocr_engine.config.dependencies.get_database_service', lambda: real_svc)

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
    # for the real Mongo fixture, query the test DB directly
    # The quota seeding may be slightly delayed on some environments; retry briefly before failing
    doc = None
    for _ in range(50):
        doc = await db.quota_limits.find_one({'user_id': user_id, 'usage_type': usage_type, 'billing_cycle': usage_svc._get_current_billing_cycle()})
        if doc is not None:
            break
        await asyncio.sleep(0.02)

    assert doc is not None, "Quota limits document was not created by subscription upsert"
    assert doc['current_usage'] <= 5
