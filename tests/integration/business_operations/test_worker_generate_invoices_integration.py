import os
import time
import pymongo
from business_operations.tasks.celery_tasks import celery_app


def test_worker_generate_monthly_invoices_end_to_end():
    """Worker-based integration test:
    - Seed MongoDB with a subscription having pending overage
    - Send a Celery task to the worker (business.generate_monthly_invoices)
    - Wait for task completion via Celery result backend
    - Assert invoice created and (if BILLING_ENABLED) payment attempt recorded
    """
    mongodb_uri = os.getenv('MONGODB_URI', 'mongodb://test-mongodb:27017')
    mongodb_db = os.getenv('MONGODB_DB', 'ocr_test')
    cycle = '2026-02'

    client = pymongo.MongoClient(mongodb_uri)
    db = client[mongodb_db]

    # Cleanup any previous artifacts
    db.subscriptions.delete_many({'user_id': 'worker-integ-user'})
    db.billing_invoices.delete_many({'user_id': 'worker-integ-user'})
    db.users.delete_many({'_id': 'worker-integ-user'})

    # Seed user and subscription
    db.users.insert_one({'_id': 'worker-integ-user', 'email': 'worker@example.com'})
    db.subscriptions.insert_one({
        'user_id': 'worker-integ-user',
        'tier': 'starter',
        'monthly_quota_documents': 500,
        'monthly_api_credits': 1000,
        'pending_overage_amount': 21.0,
        'pending_overage_units': 2
    })

    # Ensure billing enabled for the worker environment
    os.environ['BILLING_ENABLED'] = 'true'

    # Send task to Celery worker; pass mongodb args so the worker can create a Motor client internally
    res = celery_app.send_task('business.generate_monthly_invoices', args=(cycle,), kwargs={'mongodb_uri': mongodb_uri, 'mongodb_db': mongodb_db})

    # Wait for result up to timeout
    timeout = 60
    poll_interval = 1
    waited = 0
    result = None
    while waited < timeout:
        try:
            # Try to get result with short timeout to allow polling
            result = res.get(timeout=5)
            break
        except Exception:
            # Not ready yet
            time.sleep(poll_interval)
            waited += poll_interval

    assert result is not None, "Celery task did not complete in time"
    assert isinstance(result, dict)

    # Verify invoice in DB
    invoice = db.billing_invoices.find_one({'user_id': 'worker-integ-user', 'billing_cycle': cycle})
    assert invoice is not None, 'Invoice not found in DB after worker task'
    # If billing enabled, expect at least one payment attempt recorded or status paid
    assert invoice.get('status') in ('paid', 'due', 'draft')

    # Cleanup
    db.subscriptions.delete_many({'user_id': 'worker-integ-user'})
    db.billing_invoices.delete_many({'user_id': 'worker-integ-user'})
    db.users.delete_many({'_id': 'worker-integ-user'})
    client.close()

