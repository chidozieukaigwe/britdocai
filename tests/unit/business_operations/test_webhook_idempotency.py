import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from business_operations.api.v1.business_operations import stripe_webhook

pytestmark = pytest.mark.unit


class DummyCollection:
    def __init__(self):
        self._docs = []

    async def find_one(self, q, *args, **kwargs):
        for d in self._docs:
            if d.get("invoice_number") == q.get("invoice_number") or d.get(
                "user_id"
            ) == q.get("user_id"):
                return d
        return None

    async def update_one(self, query, update, upsert=False):
        for i, d in enumerate(self._docs):
            if d.get("_id") == query.get("_id") or d.get("invoice_number") == query.get(
                "invoice_number"
            ):
                if "$push" in update:
                    for k, v in update["$push"].items():
                        d.setdefault(k, []).append(v)
                if "$set" in update:
                    for k, v in update["$set"].items():
                        d[k] = v
                self._docs[i] = d
                return SimpleNamespace(matched_count=1)
        return SimpleNamespace(matched_count=0)


class DummyDB:
    def __init__(self):
        self.billing_invoices = DummyCollection()
        self.subscriptions = SimpleNamespace(update_one=lambda *a, **k: None)


class DummyRequest:
    def __init__(self, event):
        self._event = event
        self.headers = {}

    async def body(self):
        return json.dumps(self._event).encode()

    async def json(self):
        return self._event


@pytest.mark.asyncio
async def test_webhook_idempotency():
    db = DummyDB()
    invoice = {
        "_id": "inv1",
        "invoice_number": "INV-IDEMP",
        "user_id": "u1",
        "billing_cycle": "2026-02",
        "status": "due",
        "payment_attempts": [],
    }
    db.billing_invoices._docs.append(invoice)

    event = {
        "type": "invoice.payment_succeeded",
        "data": {
            "object": {
                "id": "pi_idem",
                "metadata": {
                    "invoice_number": "INV-IDEMP",
                    "user_id": "u1",
                    "billing_cycle": "2026-02",
                },
            }
        },
    }

    with patch(
        "ocr_engine.config.dependencies.get_database_service",
        return_value=SimpleNamespace(database=db),
    ):
        req = DummyRequest(event)
        res1 = await stripe_webhook(req)
        res2 = await stripe_webhook(req)

    assert res1["status"] == "ok"
    assert res2["status"] == "ok"
    updated = db.billing_invoices._docs[0]
    # Only one payment_attempt recorded despite two deliveries
    assert len(updated["payment_attempts"]) == 1
    assert updated["status"] == "paid"
