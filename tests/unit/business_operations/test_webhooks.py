import pytest
import json
import sys
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import HTTPException

from business_operations.api.v1.business_operations import stripe_webhook

pytestmark = pytest.mark.unit


class DummyCollection:
    def __init__(self):
        self._docs = []

    async def find_one(self, query, sort=None):
        # Very simple matcher for invoice_number or user_id
        for d in self._docs:
            if '_id' in query and d.get('_id') == query['_id']:
                return d
            if 'invoice_number' in query and d.get('invoice_number') == query['invoice_number']:
                return d
            if 'user_id' in query and d.get('user_id') == query['user_id'] and (not query.get('billing_cycle') or d.get('billing_cycle') == query.get('billing_cycle')):
                return d
        return None

    async def update_one(self, query, update, upsert=False):
        # apply update to the first matching doc
        for i, d in enumerate(self._docs):
            if d.get('_id') == query.get('_id') or d.get('invoice_number') == query.get('invoice_number') or d.get('user_id') == query.get('user_id'):
                # apply $push and $set simplistic
                if '$push' in update:
                    for k, v in update['$push'].items():
                        d.setdefault(k, []).append(v)
                if '$set' in update:
                    for k, v in update['$set'].items():
                        d[k] = v
                self._docs[i] = d
                return SimpleNamespace(matched_count=1)
        return SimpleNamespace(matched_count=0)


class DummyDB:
    def __init__(self):
        self.billing_invoices = DummyCollection()
        self.subscriptions = DummyCollection()


class DummyRequest:
    def __init__(self, payload, headers=None, raw_body=None):
        self._payload = payload
        self.headers = headers or {}
        self._raw_body = raw_body

    async def json(self):
        return self._payload

    async def body(self):
        if self._raw_body is not None:
            return self._raw_body
        return json.dumps(self._payload).encode()


@pytest.mark.asyncio
async def test_invoice_payment_succeeded_updates_invoice():
    db = DummyDB()
    # seed an invoice
    invoice = {'_id': 'inv1', 'invoice_number': 'INV-TEST', 'user_id': 'u1', 'billing_cycle': '2026-02', 'status': 'due', 'payment_attempts': []}
    db.billing_invoices._docs.append(invoice)

    event = {
        'type': 'invoice.payment_succeeded',
        'data': {'object': {'id': 'pi_123', 'metadata': {'invoice_number': 'INV-TEST', 'user_id': 'u1', 'billing_cycle': '2026-02'}}}
    }

    with patch('ocr_engine.config.dependencies.get_database_service', return_value=SimpleNamespace(database=db)):
        req = DummyRequest(event)
        res = await stripe_webhook(req)

    assert res['status'] == 'ok'
    updated = db.billing_invoices._docs[0]
    assert updated['status'] == 'paid'
    assert len(updated['payment_attempts']) == 1
    assert updated['payment_attempts'][0]['success'] is True


@pytest.mark.asyncio
async def test_invoice_payment_failed_updates_invoice():
    db = DummyDB()
    invoice = {'_id': 'inv2', 'invoice_number': 'INV-FAIL', 'user_id': 'u2', 'billing_cycle': '2026-02', 'status': 'due', 'payment_attempts': []}
    db.billing_invoices._docs.append(invoice)

    event = {
        'type': 'invoice.payment_failed',
        'data': {'object': {'id': 'pi_456', 'metadata': {'invoice_number': 'INV-FAIL', 'user_id': 'u2', 'billing_cycle': '2026-02'}}}
    }

    with patch('ocr_engine.config.dependencies.get_database_service', return_value=SimpleNamespace(database=db)):
        req = DummyRequest(event)
        res = await stripe_webhook(req)

    assert res['status'] == 'ok'
    updated = db.billing_invoices._docs[0]
    assert updated['status'] == 'due'
    assert len(updated['payment_attempts']) == 1
    assert updated['payment_attempts'][0]['success'] is False


@pytest.mark.asyncio
async def test_subscription_updated_updates_subscription_record():
    db = DummyDB()
    sub = {'user_id': 'u3', 'tier': 'starter'}
    db.subscriptions._docs.append(sub)

    event = {
        'type': 'customer.subscription.updated',
        'data': {'object': {'metadata': {'user_id': 'u3'}, 'status': 'active', 'items': {'data': [{'price': {'id': 'price_abc'}}]}}}
    }

    with patch('ocr_engine.config.dependencies.get_database_service', return_value=SimpleNamespace(database=db)):
        req = DummyRequest(event)
        res = await stripe_webhook(req)

    assert res['status'] == 'ok'
    assert db.subscriptions._docs[0].get('payment_status') == 'active'
    assert db.subscriptions._docs[0].get('plan') == 'price_abc'


@pytest.mark.asyncio
async def test_webhook_verifies_signature(monkeypatch):
    db = DummyDB()
    event = {
        'type': 'invoice.payment_succeeded',
        'data': {'object': {'id': 'pi_sig', 'metadata': {'invoice_number': 'INV-SIG', 'user_id': 'u4', 'billing_cycle': '2026-02'}}}
    }
    body = json.dumps(event).encode()

    calls = {}

    class FakeWebhook:
        @staticmethod
        def construct_event(payload, sig, secret):
            calls['payload'] = payload
            calls['sig'] = sig
            calls['secret'] = secret
            return event

    monkeypatch.setenv('STRIPE_WEBHOOK_SECRET', 'whsec_test')
    monkeypatch.setitem(sys.modules, 'stripe', SimpleNamespace(Webhook=FakeWebhook))

    with patch('ocr_engine.config.dependencies.get_database_service', return_value=SimpleNamespace(database=db)):
        req = DummyRequest(event, headers={'Stripe-Signature': 'sig_header'}, raw_body=body)
        res = await stripe_webhook(req)

    assert res['status'] == 'ok'
    assert calls['sig'] == 'sig_header'
    assert calls['secret'] == 'whsec_test'


@pytest.mark.asyncio
async def test_webhook_invalid_signature_returns_400(monkeypatch):
    event = {
        'type': 'invoice.payment_succeeded',
        'data': {'object': {'id': 'pi_sig', 'metadata': {'invoice_number': 'INV-SIG', 'user_id': 'u4', 'billing_cycle': '2026-02'}}}
    }
    body = json.dumps(event).encode()

    class FakeWebhook:
        @staticmethod
        def construct_event(payload, sig, secret):
            raise Exception("bad signature")

    monkeypatch.setenv('STRIPE_WEBHOOK_SECRET', 'whsec_test')
    monkeypatch.setitem(sys.modules, 'stripe', SimpleNamespace(Webhook=FakeWebhook))

    req = DummyRequest(event, headers={'Stripe-Signature': 'sig_header'}, raw_body=body)
    with pytest.raises(HTTPException) as exc:
        await stripe_webhook(req)

    assert exc.value.status_code == 400
    assert exc.value.detail == 'invalid webhook signature'
