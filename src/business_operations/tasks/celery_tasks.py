from celery import Celery
from datetime import datetime
import os

from business_operations.services.billing_service import BillingService

# Celery app config - minimal. In production, configure broker and backend via env vars
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://test-redis:6379/0')
CELERY_BACKEND_URL = os.getenv('CELERY_BACKEND_URL', 'redis://test-redis:6379/1')

celery_app = Celery('business_operations_tasks', broker=CELERY_BROKER_URL, backend=CELERY_BACKEND_URL)

@celery_app.task(name='business.generate_monthly_invoices')
def generate_monthly_invoices(cycle: str = None, mongodb_uri: str = None, mongodb_db: str = None):
    """Celery task to generate invoices for a given billing cycle.

    This is synchronous to keep Celery compatibility; it instantiates the async BillingService and runs the coroutine via asyncio.

    Accepts optional `mongodb_uri` and `mongodb_db` to let the task create its own AsyncIOMotorClient inside the task's event loop
    (useful for tests to avoid cross-event-loop Motor client usage). If not provided, the task will attempt to read
    `MONGODB_URI` and `MONGODB_DB` from the environment and use them.
    """
    if cycle is None:
        cycle = datetime.now().strftime('%Y-%m')

    import asyncio

    async def _run():
        svc = BillingService()
        # If test provided DB details, create a Motor client inside this loop and attach to service
        uri = mongodb_uri or os.getenv('MONGODB_URI')
        dbname = mongodb_db or os.getenv('MONGODB_DB')
        if uri and dbname:
            try:
                from motor.motor_asyncio import AsyncIOMotorClient
                client = AsyncIOMotorClient(uri)
                svc.db = client[dbname]
            except Exception:
                # If motor isn't available or connection fails, fall back to letting BillingService try dependency
                pass
        # In production, we'd let the service obtain the DB via dependencies. Here we just call the async method.
        return await svc.generate_invoices_for_billing_cycle(cycle)

    loop = asyncio.new_event_loop()
    try:
        result = loop.run_until_complete(_run())
    finally:
        loop.close()

    return result

# Example celery beat schedule (to be placed into Celery config in production)
# from celery.schedules import crontab
# celery_app.conf.beat_schedule = {
#     'generate-monthly-invoices': {
#         'task': 'business.generate_monthly_invoices',
#         'schedule': crontab(minute=5, hour=0, day_of_month='1'),
#     },
# }
