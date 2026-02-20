import os
import json
import pytest
import asyncio
from types import SimpleNamespace
from httpx import AsyncClient
import time
import hmac
import hashlib

try:
    from tests.integration.conftest import get_test_client  # reuse existing test bootstrap helpers
except Exception:
    get_test_client = None

pytestmark = pytest.mark.integration


def _build_stripe_signature_header(payload_bytes: bytes, secret: str) -> str:
    timestamp = str(int(time.time()))
    signed_payload = timestamp.encode() + b"." + payload_bytes
    sig = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={sig}"


class _InMemoryCollection:
    def __init__(self):
        self._docs = []

    async def insert_one(self, doc):
        # emulate pymongo InsertOneResult minimally
        self._docs.append(doc.copy())
        class R: inserted_id = doc.get('_id', None)
        return R()

    async def find_one(self, query):
        for d in self._docs:
            match = True
            for k, v in query.items():
                if d.get(k) != v:
                    match = False
                    break
            if match:
                return d
        return None

    async def delete_many(self, query):
        before = len(self._docs)
        self._docs = [d for d in self._docs if not all(d.get(k) == v for k, v in query.items())]
        class R: deleted_count = before - len(self._docs)
        return R()

    async def update_one(self, query, update, upsert=False):
        """Simple in-memory support for update_one used by webhook processing.
        Supports $set and $push (including $push: {key: {'$each': [...]} }).
        Returns a simple object with matched_count/modified_count (and upserted_id on upsert).
        """
        # find existing doc
        doc = await self.find_one(query)
        if doc is None:
            if not upsert:
                # emulate pymongo UpdateResult for no-op
                return SimpleNamespace(matched_count=0, modified_count=0)
            # perform simple upsert: create a doc from $set and $push
            new_doc = {}
            if '$set' in update:
                new_doc.update(update['$set'])
            if '$push' in update:
                for k, v in update['$push'].items():
                    if isinstance(v, dict) and '$each' in v:
                        new_doc.setdefault(k, []).extend(v['$each'])
                    else:
                        new_doc.setdefault(k, []).append(v)
            self._docs.append(new_doc)
            return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=new_doc.get('_id', None))

        # apply updates in-place
        if '$set' in update:
            for k, v in update['$set'].items():
                doc[k] = v
        if '$push' in update:
            for k, v in update['$push'].items():
                if isinstance(v, dict) and '$each' in v:
                    doc.setdefault(k, []).extend(v['$each'])
                else:
                    doc.setdefault(k, []).append(v)
        return SimpleNamespace(matched_count=1, modified_count=1)


class _InMemoryDB:
    def __init__(self):
        self.billing_invoices = _InMemoryCollection()


async def _make_test_client():
    # Prefer project helper if available
    if get_test_client is not None:
        try:
            client = await get_test_client()
            if hasattr(client, "app"):
                return client
            try:
                await client.aclose()
            except Exception:
                pass
        except Exception:
            pass

    # Fallback to in-process client
    from app.main import app
    return AsyncClient(app=app, base_url="http://test")


@pytest.mark.asyncio
async def test_stripe_webhook_double_post_integration():
    """E2E: Post the same signed Stripe invoice.payment_succeeded event twice and
    assert that only one payment_attempt is created (idempotency by tx id).
    """
    # Prefer project helper if available (it yields an async contextmanager)
    client = None
    _cm = None
    if get_test_client is not None:
        try:
            _cm = get_test_client()  # asynccontextmanager
            client = await _cm.__aenter__()
        except Exception:
            _cm = None
            client = None

    if client is None:
        # Fallback to in-process client
        from app.main import app
        client = AsyncClient(app=app, base_url="http://test")

    try:
        # Create a draft invoice in the test DB with known invoice_number
        invoice_number = "INT-DOUBLE-001"
        user_id = "test-user-double"

        db = None
        if hasattr(client, 'app'):
            db = getattr(client.app.state, '_test_db', None)
        if db is None and hasattr(client, 'state'):
            db = getattr(client.state, '_test_db', None)

        if db is None:
            # As a last resort try infrastructure registry or motor client
            try:
                from ocr_engine.config.infrastructure.registry import infrastructure_registry
                db = infrastructure_registry.get('mongodb_database')
            except Exception:
                try:
                    from motor.motor_asyncio import AsyncIOMotorClient
                    mongodb_uri = os.getenv('MONGODB_URI', 'mongodb://test-mongodb:27017')
                    mongodb_db = os.getenv('MONGODB_DB', 'ocr_test')
                    client_m = AsyncIOMotorClient(mongodb_uri)
                    db = client_m[mongodb_db]
                except Exception:
                    # Last fallback: in-memory async fake DB
                    db = _InMemoryDB()

        # Ensure we always have a DB instance (defensive fallback)
        if db is None:
            db = _InMemoryDB()

        # Ensure clean state
        try:
            if hasattr(db, 'billing_invoices') and hasattr(db.billing_invoices, 'delete_many'):
                await db.billing_invoices.delete_many({'invoice_number': invoice_number})
        except Exception:
            pass

        await db.billing_invoices.insert_one({
            # include an explicit _id in the test DB document so webhook
            # processing that expects invoice['_id'] will work with in-memory
            # or mocked DB implementations used by the test harness.
            '_id': invoice_number,
            'invoice_number': invoice_number,
            'user_id': user_id,
            'status': 'due',
            'payment_attempts': [],
            'total_amount': 10.0,
        })

        payload = {
            'type': 'invoice.payment_succeeded',
            'data': {
                'object': {
                    'id': 'evt_double_1',
                    'number': invoice_number,
                    'metadata': {'invoice_number': invoice_number, 'user_id': user_id},
                }
            }
        }

        payload_bytes = json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"}
        webhook_secret = os.getenv('STRIPE_WEBHOOK_SECRET')
        if webhook_secret:
            headers['Stripe-Signature'] = _build_stripe_signature_header(payload_bytes, webhook_secret)

        # Ensure the application's dependency provider returns our test DB instance
        from unittest.mock import patch
        with patch('ocr_engine.config.dependencies.get_database_service', return_value=SimpleNamespace(database=db)):
            res1 = await client.post('/api/v1/business/webhooks/stripe', content=payload_bytes, headers=headers)
            assert res1.status_code == 200

            res2 = await client.post('/api/v1/business/webhooks/stripe', content=payload_bytes, headers=headers)
            assert res2.status_code == 200

        inv = await db.billing_invoices.find_one({'invoice_number': invoice_number})
        attempts = inv.get('payment_attempts', [])
        assert len(attempts) == 1
        assert attempts[0]['transaction_id'] in ('evt_double_1', 'payment_intent')

    finally:
        # Close or exit the context manager appropriately
        if _cm is not None:
            try:
                await _cm.__aexit__(None, None, None)
            except Exception:
                pass
        else:
            try:
                await client.aclose()
            except Exception:
                pass
