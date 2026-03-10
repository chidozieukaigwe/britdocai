import asyncio
import os

import pytest
from pymongo import MongoClient

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_celery_task_generates_invoice_and_records_payment():
    """Integration test: exercise the celery task function (synchronously) while injecting test DB and a fake payment gateway.

    This test:
    - connects to test MongoDB via env MONGODB_URI/MONGODB_DB
    - inserts a subscription with pending_overage_amount
    - monkeypatches the task's BillingService to use a service instance with injected db
    - monkeypatches the PaymentGateway to simulate success
    - calls the celery task in a thread (it blocks) and asserts invoice and payment attempt recorded
    """
    mongodb_uri = os.getenv("MONGODB_URI", "mongodb://test-mongodb:27017/ocr_test")
    mongodb_db = os.getenv("MONGODB_DB", "ocr_test")

    # Use a synchronous pymongo client for test setup/verification to avoid cross-event-loop issues
    client = MongoClient(mongodb_uri)
    db = client[mongodb_db]

    user_id = "celery_integration_user"
    billing_cycle = os.getenv("TEST_BILLING_CYCLE") or "2026-02"

    # Clean up (synchronous pymongo operations)
    db.subscriptions.delete_many({"user_id": user_id})
    db.billing_invoices.delete_many({"user_id": user_id})
    db.users.delete_many({"_id": user_id})

    # Create user and subscription
    db.users.insert_one({"_id": user_id, "email": "celery@test.local"})
    db.subscriptions.insert_one(
        {
            "user_id": user_id,
            "tier": "starter",
            "pending_overage_amount": 55.0,
            "pending_overage_units": 1,
        }
    )

    import importlib

    celery_tasks = importlib.import_module("business_operations.tasks.celery_tasks")

    # Ensure billing is enabled for this test so the payment attempt is executed
    os.environ["BILLING_ENABLED"] = "true"

    # Monkeypatch PaymentGateway to simulate success
    import business_operations.services.payment_gateway as pgmod

    class FakeGateway:
        def charge(self, user_id, amount, currency="USD", **kwargs):
            return {"success": True, "transaction_id": "tx_fake_123", "error": None}

    # Ensure billing uses our fake gateway regardless of PAYMENT_GATEWAY env
    from unittest.mock import patch

    with patch(
        "business_operations.services.payment_gateway.get_default_gateway",
        return_value=FakeGateway(),
    ):
        # Call the task (it's synchronous and creates its own loop) via thread to avoid blocking pytest event loop
        # Pass mongodb_uri and mongodb_db so the task creates its own Motor client inside its event loop
        res = await asyncio.to_thread(
            celery_tasks.generate_monthly_invoices,
            billing_cycle,
            mongodb_uri,
            mongodb_db,
        )

    # Check DB for invoice (synchronous)
    invoice = db.billing_invoices.find_one(
        {"user_id": user_id, "billing_cycle": billing_cycle}
    )
    assert invoice is not None
    assert invoice.get("status") == "paid"
    assert isinstance(invoice.get("payment_attempts"), list)
    assert len(invoice.get("payment_attempts")) >= 1
    assert invoice["payment_attempts"][0].get("success") is True

    # Cleanup
    db.subscriptions.delete_many({"user_id": user_id})
    db.billing_invoices.delete_many({"user_id": user_id})
    db.users.delete_many({"_id": user_id})
