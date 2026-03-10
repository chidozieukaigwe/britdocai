import asyncio
import os
from unittest.mock import patch

import pytest
from motor.motor_asyncio import AsyncIOMotorClient


@pytest.mark.asyncio
async def test_generate_monthly_invoices_creates_invoice_and_charges():
    """Integration-style test: seed MongoDB with a subscription pending overage, patch payment gateway to succeed,
    call the celery task function `generate_monthly_invoices` synchronously (it opens its own event loop),
    and assert an invoice document is created and marked paid.

    This runs inside the test Docker environment; the MongoDB test service is expected at mongodb://test-mongodb:27017
    and the test database is `ocr_test` (same as the test compose setup).
    """
    # Test config
    mongodb_uri = os.getenv("MONGODB_URI", "mongodb://test-mongodb:27017")
    mongodb_db = os.getenv("MONGODB_DB", "ocr_test")
    cycle = "2026-02"

    # Connect with motor to seed data (async)
    client = AsyncIOMotorClient(mongodb_uri)
    db = client[mongodb_db]

    # Cleanup any previous test artifacts
    await db.subscriptions.delete_many({"user_id": "integ-user-1"})
    await db.billing_invoices.delete_many({"user_id": "integ-user-1"})
    await db.users.delete_many({"_id": "integ-user-1"})

    # Insert a user
    await db.users.insert_one(
        {"_id": "integ-user-1", "email": "integ@example.com", "client_id": None}
    )

    # Insert a subscription with pending overage amount
    sub = {
        "user_id": "integ-user-1",
        "tier": "starter",
        "monthly_quota_documents": 500,
        "monthly_api_credits": 1000,
        "pending_overage_amount": 42.5,
        "pending_overage_units": 5,
    }
    await db.subscriptions.insert_one(sub)

    # Patch the payment gateway to simulate successful payment
    from business_operations.tasks.celery_tasks import \
        generate_monthly_invoices

    class DummyGateway:
        # Make the fake gateway accept optional keyword args so it's compatible with the real gateway signature
        def charge(self, user_id, amount, currency="GBP", **kwargs):
            return {"success": True, "transaction_id": "tx-integ-123", "error": None}

    # Patch get_default_gateway in the payment gateway module
    with patch(
        "business_operations.services.payment_gateway.get_default_gateway",
        return_value=DummyGateway(),
    ):
        # Ensure billing enabled
        os.environ["BILLING_ENABLED"] = "true"

        # Call the celery task function synchronously in a thread to avoid blocking the event loop
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            None, generate_monthly_invoices, cycle, mongodb_uri, mongodb_db
        )

    # Allow small delay for DB writes to be visible
    await asyncio.sleep(0.1)

    # Assert invoice exists in DB and is marked paid
    invoice = await db.billing_invoices.find_one(
        {"user_id": "integ-user-1", "billing_cycle": cycle}
    )
    assert invoice is not None
    assert invoice.get("status") == "paid" or any(
        a.get("success") for a in invoice.get("payment_attempts", [])
    )

    # Clean up
    await db.subscriptions.delete_many({"user_id": "integ-user-1"})
    await db.billing_invoices.delete_many({"user_id": "integ-user-1"})
    await db.users.delete_many({"_id": "integ-user-1"})
    client.close()
