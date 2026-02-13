from celery import Celery
from datetime import datetime
import os
import json

from business_operations.services.billing_service import BillingService

# Celery app config - minimal. In production, configure broker and backend via env vars
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://test-redis:6379/0')
CELERY_BACKEND_URL = os.getenv('CELERY_BACKEND_URL', 'redis://test-redis:6379/1')

celery_app = Celery('business_operations_tasks', broker=CELERY_BROKER_URL, backend=CELERY_BACKEND_URL)

# Load beat schedule from environment (deploy config should provide CELERY_BEAT_SCHEDULE_JSON).
# Example value (JSON-encoded):
# {
#   "generate-monthly-invoices": {
#       "task": "business.generate_monthly_invoices",
#       "schedule": {"type": "crontab", "minute": "5", "hour": "0", "day_of_month": "1"}
#   }
# }
# The schedule entries are converted to celery beat schedule format; support only crontab for now.
celery_beat_schedule_json = os.getenv('CELERY_BEAT_SCHEDULE_JSON')
if celery_beat_schedule_json:
    try:
        schedule_cfg = json.loads(celery_beat_schedule_json)
        from celery.schedules import crontab

        beat_schedule = {}
        for name, entry in schedule_cfg.items():
            task = entry.get('task')
            sched = entry.get('schedule', {})
            if sched.get('type') == 'crontab':
                # build crontab params
                minute = sched.get('minute', '0')
                hour = sched.get('hour', '0')
                day_of_month = sched.get('day_of_month', '*')
                month_of_year = sched.get('month_of_year', '*')
                day_of_week = sched.get('day_of_week', '*')
                beat_schedule[name] = {
                    'task': task,
                    'schedule': crontab(minute=minute, hour=hour, day_of_month=day_of_month, month_of_year=month_of_year, day_of_week=day_of_week)
                }
            else:
                # unsupported schedule type - skip
                continue
        if beat_schedule:
            celery_app.conf.beat_schedule = beat_schedule
    except Exception:
        # ignore if schedule parsing fails; deploy config may not provide schedule
        pass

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

@celery_app.task(name='business.retry_due_invoices')
def retry_due_invoices_task(max_retries: int = None, mongodb_uri: str = None, mongodb_db: str = None):
    """Celery task wrapper to call BillingService.retry_due_invoices synchronously in a new event loop."""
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
                pass
        return await svc.retry_due_invoices(max_retries=max_retries)

    loop = asyncio.new_event_loop()
    try:
        result = loop.run_until_complete(_run())
    finally:
        loop.close()

    return result

# No schedule hardcoded in this module; deploy should set CELERY_BEAT_SCHEDULE_JSON in docker-compose or k8s.
