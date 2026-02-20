import json
import time
import hmac
import hashlib
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.mark.integration
def test_stripe_invoice_payment_succeeded_signed():
    # Prepare a fake DB with billing_invoices collection (app expects billing_invoices)
    class _FakeCollection:
        def __init__(self):
            self._docs = []

        async def find_one(self, query, sort=None):
            for d in self._docs:
                if query.get('invoice_number') and d.get('invoice_number') == query.get('invoice_number'):
                    return d
            return None

        async def update_one(self, q, update, upsert=False):
            for d in self._docs:
                if d.get('_id') == q.get('_id') or d.get('invoice_number') == q.get('invoice_number'):
                    if '$set' in update:
                        d.update(update['$set'])
                    if '$push' in update:
                        key, val = next(iter(update['$push'].items()))
                        d.setdefault(key, []).append(val)
                    return SimpleNamespace(modified_count=1)
            return SimpleNamespace(modified_count=0)

    class _FakeDB:
        def __init__(self):
            # application expects .billing_invoices
            self.billing_invoices = _FakeCollection()

    fake_db = _FakeDB()
    invoice = {'_id': 'inv-int-123', 'invoice_number': 'INV-SIGNED-1', 'user_id': 'user-1', 'billing_cycle': '2026-02', 'status': 'draft', 'payment_attempts': []}
    fake_db.billing_invoices._docs.append(invoice)

    event = {
        'id': 'evt_signed_test',
        'type': 'invoice.payment_succeeded',
        'data': {'object': {'id': 'stripe_inv_1', 'metadata': {'invoice_number': 'INV-SIGNED-1'}, 'amount_paid': 100}}
    }

    body = json.dumps(event)
    secret = "whsec_test"
    timestamp = int(time.time())
    signed_payload = f"{timestamp}.{body}"
    sig = hmac.new(secret.encode('utf-8'), signed_payload.encode('utf-8'), hashlib.sha256).hexdigest()
    sig_header = f"t={timestamp},v1={sig}"

    fake_service = SimpleNamespace(database=fake_db)

    with patch('ocr_engine.config.dependencies.get_database_service', return_value=fake_service):
        client = TestClient(app)
        res = client.post('/api/v1/business/webhooks/stripe', data=body, headers={'Stripe-Signature': sig_header, 'Content-Type': 'application/json'})

    assert res.status_code == 200
    updated = fake_db.billing_invoices._docs[0]
    assert updated['status'] == 'paid'
    assert len(updated['payment_attempts']) == 1
    assert updated['payment_attempts'][0]['success'] is True


@pytest.mark.integration
def test_stripe_invoice_payment_succeeded_signed_with_sdk():
    """
    Variant of the signed webhook test that uses the real stripe SDK to generate a test signature header
    when the stripe package is available in the environment. If stripe is not importable this test is skipped.
    """
    try:
        import stripe
    except Exception:
        pytest.skip("stripe SDK not installed; skipping real-signed webhook test")

    # Prepare fake DB similar to the previous test
    class _FakeCollection:
        def __init__(self):
            self._docs = []

        async def find_one(self, query, sort=None):
            for d in self._docs:
                if query.get('invoice_number') and d.get('invoice_number') == query.get('invoice_number'):
                    return d
            return None

        async def update_one(self, q, update, upsert=False):
            for d in self._docs:
                if d.get('_id') == q.get('_id') or d.get('invoice_number') == q.get('invoice_number'):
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
    invoice = {'_id': 'inv-int-456', 'invoice_number': 'INV-SDK-1', 'user_id': 'user-1', 'billing_cycle': '2026-02', 'status': 'draft', 'payment_attempts': []}
    fake_db.billing_invoices._docs.append(invoice)

    event = {
        'id': 'evt_signed_sdk_test',
        'type': 'invoice.payment_succeeded',
        'data': {'object': {'id': 'stripe_inv_sdk_1', 'metadata': {'invoice_number': 'INV-SDK-1'}, 'amount_paid': 100}}
    }

    body = json.dumps(event)

    # Use stripe SDK helper to generate a test signature header if available
    secret = "whsec_test"
    timestamp = int(time.time())
    try:
        # stripe.Webhook has a utility to generate test headers in newer SDKs
        sig_header = stripe.WebhookSignature._make_header(timestamp, body, secret) if hasattr(stripe, 'WebhookSignature') else None
    except Exception:
        sig_header = None

    # Fallback: try stripe.Webhook.generate_test_header if present
    if not sig_header:
        try:
            sig_header = stripe.Webhook.generate_test_header(payload=body, secret=secret, timestamp=timestamp)
        except Exception:
            # As a last resort construct HMAC like in other test
            signed_payload = f"{timestamp}.{body}"
            sig = hmac.new(secret.encode('utf-8'), signed_payload.encode('utf-8'), hashlib.sha256).hexdigest()
            sig_header = f"t={timestamp},v1={sig}"

    fake_service = SimpleNamespace(database=fake_db)

    with patch('ocr_engine.config.dependencies.get_database_service', return_value=fake_service):
        client = TestClient(app)
        res = client.post('/api/v1/business/webhooks/stripe', data=body, headers={'Stripe-Signature': sig_header, 'Content-Type': 'application/json'})

    assert res.status_code == 200
    updated = fake_db.billing_invoices._docs[0]
    assert updated['status'] == 'paid'
    assert len(updated['payment_attempts']) == 1
    assert updated['payment_attempts'][0]['success'] is True

