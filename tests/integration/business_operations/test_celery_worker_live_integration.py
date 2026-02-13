import os
import time
import pytest
from pymongo import MongoClient

# Import the celery app used by the application
from src.business_operations.tasks.celery_tasks import celery_app

pytestmark = pytest.mark.integration


def test_celery_worker_processes_generate_monthly_invoices():
    """Integration test that sends a task through the real Celery broker and asserts
    the worker processed it by checking MongoDB for the generated invoice.

    This test requires the `test-celery` service (worker) and `test-redis`/`test-mongodb`
    from `docker-compose.test.yml` to be up. The CI runner uses docker-compose to start
    these services; when run locally, use the test compose file.
    """
    mongodb_uri = os.getenv('MONGODB_URI', 'mongodb://test-mongodb:27017/ocr_test')
    # Connect synchronously to MongoDB for assertion
    client = MongoClient(mongodb_uri)
    db = client.get_default_database()

    billing_cycle = '2026-02'
    test_user = 'integ_user_celery'

    # Ensure a clean state for this test user
    db.subscriptions.delete_many({'user_id': test_user})
    db.billing_invoices.delete_many({'user_id': test_user, 'billing_cycle': billing_cycle})

    # Insert a subscription with pending overage so the billing task will generate an invoice
    db.subscriptions.insert_one({
        'user_id': test_user,
        'tier': 'starter',
        'pending_overage_amount': 15.0,
        'pending_overage_units': 3,
        'monthly_quota_documents': 500
    })

    # Send the celery task through the broker. The worker (test-celery) should pick it up.
    async_result = celery_app.send_task('business.generate_monthly_invoices', args=(billing_cycle,))

    # Wait for task completion (timeout after 60s) — result.get will block until completion
    try:
        async_result.get(timeout=60)
    except Exception as e:
        pytest.fail(f"Celery task failed or timed out: {e}")

    # Poll MongoDB for up to 10s to allow the worker to persist the invoice
    found = None
    deadline = time.time() + 10
    while time.time() < deadline:
        found = db.billing_invoices.find_one({'user_id': test_user, 'billing_cycle': billing_cycle})
        if found:
            break
        time.sleep(0.5)

    assert found is not None, "Invoice was not created by the Celery worker"

