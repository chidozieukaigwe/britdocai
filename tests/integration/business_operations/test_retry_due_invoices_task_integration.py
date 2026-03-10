import asyncio
import os

import pytest
from pymongo import MongoClient

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_retry_due_invoices_task_pays_invoice():
    """Integration test: create a due invoice and ensure retry_due_invoices_task charges it."""
    mongodb_uri = os.getenv("MONGODB_URI", "mongodb://test-mongodb:27017/ocr_test")
    mongodb_db = os.getenv("MONGODB_DB", "ocr_test")

    client = MongoClient(mongodb_uri)
    db = client[mongodb_db]

    user_id = "retry_user"
    billing_cycle = "2026-02"

    # Cleanup
    db.subscriptions.delete_many({"user_id": user_id})
    db.billing_invoices.delete_many(
        {"user_id": user_id, "billing_cycle": billing_cycle}
    )
    db.users.delete_many({"_id": user_id})

    # Create user and invoice in due state
    db.users.insert_one({"_id": user_id, "email": "retry@test.local"})
    db.subscriptions.insert_one(
        {"user_id": user_id, "tier": "starter", "monthly_quota_documents": 100}
    )

    invoice = {
        "user_id": user_id,
        "billing_cycle": billing_cycle,
        "invoice_number": "INV-RETRY-001",
        "total_amount": 42.0,
        "status": "due",
        "payment_attempts": [],
    }
    db.billing_invoices.insert_one(invoice)

    # Monkeypatch PaymentGateway by replacing module class
    import importlib

    celery_tasks = importlib.import_module("business_operations.tasks.celery_tasks")
    import business_operations.services.payment_gateway as pgmod

    class FakeGateway:
        def charge(self, user_id, amount, currency="GBP", **kwargs):
            return {"success": True, "transaction_id": "tx_retry_123", "error": None}

    pgmod.PaymentGateway = FakeGateway

    # Call the retry task synchronously in a thread (it creates its own loop)
    from unittest.mock import patch

    with patch(
        "business_operations.services.payment_gateway.get_default_gateway",
        return_value=FakeGateway(),
    ):
        res = await asyncio.to_thread(
            celery_tasks.retry_due_invoices_task, None, mongodb_uri, mongodb_db
        )

    # Check DB for invoice updated to paid and payment_attempts recorded
    inv = db.billing_invoices.find_one(
        {"user_id": user_id, "billing_cycle": billing_cycle}
    )
    assert inv is not None
    assert inv.get("status") == "paid"
    assert isinstance(inv.get("payment_attempts"), list)
    assert len(inv.get("payment_attempts")) >= 1
    assert inv["payment_attempts"][-1].get("success") is True

    # Cleanup
    db.subscriptions.delete_many({"user_id": user_id})
    db.billing_invoices.delete_many(
        {"user_id": user_id, "billing_cycle": billing_cycle}
    )
    db.users.delete_many({"_id": user_id})
