import os
from datetime import datetime

import pytest
from motor.motor_asyncio import AsyncIOMotorClient

from business_operations.services.billing_service import BillingService

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_generate_invoices_creates_invoice_and_resets_pending():
    # Connect directly to test MongoDB (integration environment provides MONGODB_URI/MONGODB_DB)
    mongodb_uri = os.getenv("MONGODB_URI", "mongodb://test-mongodb:27017/ocr_test")
    mongodb_db = os.getenv("MONGODB_DB", "ocr_test")
    client = AsyncIOMotorClient(mongodb_uri)
    db = client[mongodb_db]

    # Prepare subscription document
    user_id = "integration_user_1"
    billing_cycle = datetime.now().strftime("%Y-%m")

    sub_doc = {
        "user_id": user_id,
        "tier": "starter",
        "monthly_price": 29.99,
        "pending_overage_amount": 42.0,
        "pending_overage_units": 3,
        "monthly_quota_documents": 500,
    }

    # Ensure clean state
    await db.subscriptions.delete_many({"user_id": user_id})
    await db.billing_invoices.delete_many({"user_id": user_id})

    await db.subscriptions.insert_one(sub_doc)

    svc = BillingService()
    # Use the same motor DB client for the service to avoid dependency bootstrap in test process
    svc.db = db
    summary = await svc.generate_invoices_for_billing_cycle(billing_cycle)

    # Assert invoice created
    assert isinstance(summary, dict)
    assert summary["created"] >= 1

    invoice = await db.billing_invoices.find_one(
        {"user_id": user_id, "billing_cycle": billing_cycle}
    )
    assert invoice is not None
    assert invoice.get("total_amount", 0) >= 0

    # Assert pending overage reset
    sub_after = await db.subscriptions.find_one({"user_id": user_id})
    assert sub_after is not None
    assert sub_after.get("pending_overage_amount", 0) == 0
    assert sub_after.get("pending_overage_units", 0) == 0
