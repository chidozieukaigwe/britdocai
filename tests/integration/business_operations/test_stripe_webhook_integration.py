import pytest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.main import app


@pytest.mark.integration
def test_stripe_invoice_payment_succeeded_updates_invoice():
    # Prepare a fake DB with a billing_invoices collection
    class _FakeCollection:
        def __init__(self):
            self._docs = []

        async def find_one(self, query, sort=None):
            # simple find by invoice_number or user_id
            for d in self._docs:
                if query.get('invoice_number') and d.get('invoice_number') == query.get('invoice_number'):
                    return d
                if query.get('user_id') and d.get('user_id') == query.get('user_id') and d.get('billing_cycle') == query.get('billing_cycle'):
                    return d
            return None

        async def update_one(self, q, update, upsert=False):
            for d in self._docs:
                if d.get('_id') == q.get('_id'):
                    # support simple $set and $push for our test
                    if '$set' in update:
                        d.update(update['$set'])
                    if '$push' in update:
                        key, val = next(iter(update['$push'].items()))
                        d.setdefault(key, []).append(val)
                    return SimpleNamespace(modified_count=1)
            return SimpleNamespace(modified_count=0)

    class _FakeDB:
        def __init__(self):
            self.billing_invoices = _FakeCollection()

    fake_db = _FakeDB()
    invoice = {'_id': 'inv1', 'invoice_number': 'INV-INT', 'user_id': 'user-1', 'billing_cycle': '2026-02', 'status': 'due', 'payment_attempts': []}
    fake_db.billing_invoices._docs.append(invoice)

    event = {
        'type': 'invoice.payment_succeeded',
        'data': {'object': {'id': 'pi_int_123', 'metadata': {'invoice_number': 'INV-INT', 'user_id': 'user-1', 'billing_cycle': '2026-02'}}}
    }

    fake_service = SimpleNamespace(database=fake_db)

    with patch('ocr_engine.config.dependencies.get_database_service', return_value=fake_service):
        client = TestClient(app)
        res = client.post('/api/v1/business/webhooks/stripe', json=event)

    assert res.status_code == 200
    updated = fake_db.billing_invoices._docs[0]
    assert updated['status'] == 'paid'
    assert len(updated['payment_attempts']) == 1
    assert updated['payment_attempts'][0]['success'] is True

