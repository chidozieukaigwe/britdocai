import os
import time

import pytest
from celery.contrib.testing.worker import start_worker
from pymongo import MongoClient

# Import the celery app used by the application
from src.business_operations.tasks.celery_tasks import celery_app

pytestmark = pytest.mark.integration


def test_celery_worker_processes_generate_monthly_invoices():
    """Integration test that starts a Celery worker locally (in-process) and sends a task through the broker.

    This is more robust than relying on a separate `test-celery` container. The worker started here will consume
    from the same broker (`CELERY_BROKER_URL` env) and execute the task.
    """
    mongodb_uri = os.getenv("MONGODB_URI", "mongodb://test-mongodb:27017")
    mongodb_db = os.getenv("MONGODB_DB", "ocr_test")
    # Connect synchronously to MongoDB for assertion
    client = MongoClient(mongodb_uri)
    db = client[mongodb_db]

    billing_cycle = "2026-02"
    test_user = "integ_user_celery"

    # Ensure a clean state for this test user
    db.subscriptions.delete_many({"user_id": test_user})
    db.billing_invoices.delete_many(
        {"user_id": test_user, "billing_cycle": billing_cycle}
    )

    # Insert a subscription with pending overage so the billing task will generate an invoice
    db.subscriptions.insert_one(
        {
            "user_id": test_user,
            "tier": "starter",
            "pending_overage_amount": 15.0,
            "pending_overage_units": 3,
            "monthly_quota_documents": 500,
        }
    )

    # Start an in-process worker; it will use the celery_app configuration (broker from env)
    with start_worker(celery_app, perform_ping_check=False):
        # Send the celery task through the broker. The in-process worker should pick it up.
        # Provide MongoDB connection info so the worker can create its own Motor client
        # inside the task's event loop to avoid dependency/bootstrap issues.
        mongodb_uri_arg = os.getenv("MONGODB_URI", "mongodb://test-mongodb:27017")
        mongodb_db_arg = os.getenv("MONGODB_DB", "ocr_test")
        celery_app.send_task(
            "business.generate_monthly_invoices",
            args=(billing_cycle, mongodb_uri_arg, mongodb_db_arg),
        )

        # Poll MongoDB for up to 30s to allow the worker to persist the invoice
        found = None
        deadline = time.time() + 30
        while time.time() < deadline:
            found = db.billing_invoices.find_one(
                {"user_id": test_user, "billing_cycle": billing_cycle}
            )
            if found:
                break
            time.sleep(0.5)

    assert found is not None, "Invoice was not created by the Celery worker"
