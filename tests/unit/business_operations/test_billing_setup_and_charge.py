import asyncio
from types import SimpleNamespace

import pytest

from business_operations.api.v1 import business_operations as api_mod
from business_operations.services.billing_service import BillingService


class FakeCollection:
    def __init__(self):
        self.data = {}

    async def find_one(self, query):
        uid = query.get("user_id")
        return self.data.get(uid)

    async def insert_one(self, doc):
        uid = doc.get("user_id")
        self.data[uid] = dict(doc)

        class R:
            pass

        r = R()
        r.inserted_id = f"inserted-{uid}"
        return r

    async def update_one(self, query, update, upsert=False):
        uid = query.get("user_id")
        if uid not in self.data:
            if upsert:
                self.data[uid] = {}
            else:
                return SimpleNamespace(matched_count=0)
        # Apply simple $set semantics
        set_doc = update.get("$set") or {}
        # Support dotted key for metadata.default_payment_method
        for k, v in set_doc.items():
            if "." in k:
                top, rest = k.split(".", 1)
                if top not in self.data[uid] or not isinstance(
                    self.data[uid][top], dict
                ):
                    self.data[uid][top] = {}
                self.data[uid][top][rest] = v
            else:
                self.data[uid][k] = v
        return SimpleNamespace(matched_count=1)


class FakeDB:
    def __init__(self):
        self.subscriptions = FakeCollection()
        self.billing_invoices = FakeCollection()


@pytest.mark.asyncio
async def test_billing_setup_customer_creates_and_persists(monkeypatch):
    db = FakeDB()

    # Patch get_database_service to return our fake db
    monkeypatch.setattr(
        "ocr_engine.config.dependencies.get_database_service",
        lambda: SimpleNamespace(database=db),
    )

    # Fake stripe module with minimal methods
    class FakeStripe:
        class Customer:
            @staticmethod
            def create(email=None, metadata=None):
                return {"id": "cus_test_123"}

            @staticmethod
            def modify(cid, invoice_settings=None):
                return {"id": cid}

        class PaymentMethod:
            @staticmethod
            def attach(pm, customer=None):
                return None

    # Patch StripeGateway._get_stripe to return the fake stripe module
    monkeypatch.setattr(
        "business_operations.services.stripe_gateway.StripeGateway._get_stripe",
        lambda self: FakeStripe,
    )

    current_user = SimpleNamespace(id="user-1", email="u@example.com")

    res = await api_mod.billing_setup_customer("pm_test_1", current_user=current_user)

    assert res.get("status") == "ok"
    # Subscription should now have stripe_customer_id and metadata.default_payment_method
    sub = await db.subscriptions.find_one({"user_id": str(current_user.id)})
    assert sub is not None
    assert sub.get("stripe_customer_id") == "cus_test_123"
    md = sub.get("metadata", {})
    assert md.get("default_payment_method") == "pm_test_1"


@pytest.mark.asyncio
async def test_billing_service_uses_subscription_customer_when_charging(monkeypatch):
    db = FakeDB()

    # Prepare subscription with stripe_customer_id and default payment method
    db.subscriptions.data["user-10"] = {
        "user_id": "user-10",
        "stripe_customer_id": "cus_42",
        "metadata": {"default_payment_method": "pm_abc"},
    }

    # Fake gateway to capture inputs
    called = {}

    class FakeGateway:
        def charge(self, user_id, amount, currency="GBP", **kwargs):
            called["user_id"] = user_id
            called["amount"] = amount
            called.update(kwargs)
            return {"success": True, "transaction_id": "tx_1", "error": None}

    monkeypatch.setattr(
        "business_operations.services.payment_gateway.get_default_gateway",
        lambda: FakeGateway(),
    )

    svc = BillingService()

    # Create a fake invoice_doc with required fields
    invoice_doc = {
        "user_id": "user-10",
        "total_amount": 12.34,
        "currency": "GBP",
        "_id": "inv_1",
        "invoice_number": "INV-1",
    }

    res = await svc._attempt_charge_invoice(invoice_doc, db)

    assert res.get("success") is True
    # Ensure gateway was called with customer_id and payment_method extracted from subscription
    assert called.get("customer_id") == "cus_42"
    assert called.get("payment_method") == "pm_abc"
