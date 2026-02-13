import os
import pytest
import asyncio
from motor.motor_asyncio import AsyncIOMotorClient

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

    client = AsyncIOMotorClient(mongodb_uri)
    db = client[mongodb_db]

    user_id = "celery_integration_user"
    billing_cycle = os.getenv('TEST_BILLING_CYCLE') or "2026-02"

    # Clean up
    await db.subscriptions.delete_many({"user_id": user_id})
    await db.billing_invoices.delete_many({"user_id": user_id})
    await db.users.delete_many({"_id": user_id})

    # Create user and subscription
    await db.users.insert_one({"_id": user_id, "email": "celery@test.local"})
    await db.subscriptions.insert_one({"user_id": user_id, "tier": "starter", "pending_overage_amount": 55.0, "pending_overage_units": 1})

    # Prepare BillingService instance with injected db
    from business_operations.services.billing_service import BillingService
    svc = BillingService()
    svc.db = db

    # Monkeypatch the task module to return our svc when instantiated
    import importlib
    celery_tasks = importlib.import_module('business_operations.tasks.celery_tasks')
    celery_tasks.BillingService = lambda: svc

    # Monkeypatch PaymentGateway to simulate success
    import business_operations.services.payment_gateway as pgmod

    class FakeGateway:
        def charge(self, user_id, amount, currency='USD'):
            return {"success": True, "transaction_id": "tx_fake_123", "error": None}

    pgmod.PaymentGateway = FakeGateway

    # Call the task (it's synchronous and creates its own loop) via thread to avoid blocking pytest event loop
    res = await asyncio.to_thread(celery_tasks.generate_monthly_invoices, billing_cycle)

    # Check DB for invoice
    invoice = await db.billing_invoices.find_one({"user_id": user_id, "billing_cycle": billing_cycle})
    assert invoice is not None
    assert invoice.get('status') == 'paid'
    assert isinstance(invoice.get('payment_attempts'), list)
    assert len(invoice.get('payment_attempts')) >= 1
    assert invoice['payment_attempts'][0].get('success') is True

    # Cleanup
    await db.subscriptions.delete_many({"user_id": user_id})
    await db.billing_invoices.delete_many({"user_id": user_id})
    await db.users.delete_many({"_id": user_id})

