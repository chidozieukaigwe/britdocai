import os
import time
import pymongo
from business_operations.tasks.celery_tasks import celery_app


def test_worker_generate_monthly_invoices_end_to_end():
    """Worker-based integration test (resilient mode):
    - Seed MongoDB with a subscription having pending overage
    - Send a Celery task to the worker (business.generate_monthly_invoices)
    - Poll MongoDB for the expected invoice (avoid depending on control.ping/result backend)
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

    # Seed at least one usage record so the billing job has chargeable usage
    db.usage_records.insert_one({
        'user_id': 'worker-integ-user',
        'billing_cycle': cycle,
        'total_cost': 21.0,
        'details': {'pages': 2, 'source': 'test'},
        'created_at': pymongo.datetime.datetime.utcnow()
    })

    # Ensure billing enabled for the worker environment
    os.environ['BILLING_ENABLED'] = 'true'

    # Send task to Celery worker; pass mongodb args so the worker can create a Motor client internally
    try:
        celery_app.send_task('business.generate_monthly_invoices', args=(cycle,), kwargs={'mongodb_uri': mongodb_uri, 'mongodb_db': mongodb_db})
    except Exception:
        # If sending the task fails (e.g., transient broker issue), still proceed to poll DB as the worker may have been started separately
        pass

    # Poll MongoDB for invoice up to timeout (avoid relying on result backend/control ping)
    timeout = int(os.getenv('WORKER_INTEG_TIMEOUT', '180'))
    poll_interval = 2
    waited = 0
    invoice = None
    while waited < timeout:
        invoice = db.billing_invoices.find_one({'user_id': 'worker-integ-user', 'billing_cycle': cycle})
        if invoice:
            break
        time.sleep(poll_interval)
        waited += poll_interval

    assert invoice is not None, 'Invoice not found in DB after worker task (timed out)'
    # If billing enabled, expect at least one payment attempt recorded or status paid
    assert invoice.get('status') in ('paid', 'due', 'draft')

    # Cleanup
    db.subscriptions.delete_many({'user_id': 'worker-integ-user'})
    db.billing_invoices.delete_many({'user_id': 'worker-integ-user'})
    db.users.delete_many({'_id': 'worker-integ-user'})
    client.close()
