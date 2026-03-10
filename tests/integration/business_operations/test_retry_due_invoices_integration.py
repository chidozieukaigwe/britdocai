import os
from datetime import datetime
from unittest.mock import patch

import pytest
from motor.motor_asyncio import AsyncIOMotorClient

from business_operations.services.billing_service import BillingService


@pytest.mark.asyncio
async def test_retry_due_invoices_marks_paid(monkeypatch):
    mongodb_uri = os.getenv("MONGODB_URI", "mongodb://test-mongodb:27017")
    mongodb_db = os.getenv("MONGODB_DB", "ocr_test")
    client = AsyncIOMotorClient(mongodb_uri)
    db = client[mongodb_db]

    # Cleanup
    await db.billing_invoices.delete_many({"user_id": "integ-user-2"})
    await db.subscriptions.delete_many({"user_id": "integ-user-2"})
    await db.users.delete_many({"_id": "integ-user-2"})

    # Create user and a due invoice
    await db.users.insert_one({"_id": "integ-user-2", "email": "integ2@example.com"})
    invoice_doc = {
        "user_id": "integ-user-2",
        "billing_cycle": "2026-02",
        "total_amount": 10.0,
        "status": "due",
        "payment_attempts": [],
        "invoice_number": "INV-INTEG-RETRY",
    }
    res = await db.billing_invoices.insert_one(invoice_doc)

    # Dummy gateway that succeeds
    class DummyGateway:
        def charge(self, user_id, amount, currency="GBP"):
            return {"success": True, "transaction_id": "tx-retry-1", "error": None}

    # Patch get_default_gateway to return DummyGateway
    with patch(
        "business_operations.services.payment_gateway.get_default_gateway",
        return_value=DummyGateway(),
    ):
        svc = BillingService()
        svc.db = db
        result = await svc.retry_due_invoices(max_retries=3)

    # Refresh invoice
    invoice = await db.billing_invoices.find_one({"_id": res.inserted_id})

    assert invoice is not None
    assert invoice.get("status") == "paid" or any(
        a.get("success") for a in invoice.get("payment_attempts", [])
    )
    assert result.get("paid", 0) >= 1

    # Cleanup
    await db.billing_invoices.delete_many({"user_id": "integ-user-2"})
    await db.subscriptions.delete_many({"user_id": "integ-user-2"})
    await db.users.delete_many({"_id": "integ-user-2"})
    client.close()
