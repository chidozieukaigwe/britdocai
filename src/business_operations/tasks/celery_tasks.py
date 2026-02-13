from celery import Celery
from datetime import datetime
import os

from business_operations.services.billing_service import BillingService

# Celery app config - minimal. In production, configure broker and backend via env vars
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://test-redis:6379/0')
CELERY_BACKEND_URL = os.getenv('CELERY_BACKEND_URL', 'redis://test-redis:6379/1')

celery_app = Celery('business_operations_tasks', broker=CELERY_BROKER_URL, backend=CELERY_BACKEND_URL)

@celery_app.task(name='business.generate_monthly_invoices')
def generate_monthly_invoices(cycle: str = None):
    """Celery task to generate invoices for a given billing cycle.

    This is synchronous to keep Celery compatibility; it instantiates the async BillingService and runs the coroutine via asyncio.
    """
    if cycle is None:
        cycle = datetime.now().strftime('%Y-%m')

    import asyncio

    async def _run():
        svc = BillingService()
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

