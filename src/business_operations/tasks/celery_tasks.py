import json
import logging
import os
from datetime import datetime

from celery import Celery

from ocr_engine.utils.secrets import read_secret

logger = logging.getLogger(__name__)

try:
    import sentry_sdk

    try:
        from sentry_sdk.integrations.celery import CeleryIntegration
    except Exception:
        CeleryIntegration = None

    _sentry_dsn = None
    try:
        _sentry_dsn = read_secret("SENTRY_DSN") or os.getenv("SENTRY_DSN")
    except Exception:
        _sentry_dsn = os.getenv("SENTRY_DSN")

    if _sentry_dsn:
        try:
            integrations = [CeleryIntegration()] if CeleryIntegration else []
            sentry_sdk.init(
                dsn=_sentry_dsn, integrations=integrations, traces_sample_rate=0.0
            )
            logger.info("Sentry initialized for Celery tasks")
        except Exception:
            logger.debug("Failed to init Sentry in celery_tasks", exc_info=True)
except Exception:
    # Sentry optional; don't fail task module import if it's missing
    pass

from business_operations.services.billing_service import BillingService

# Celery app config - minimal. In production, configure broker and backend via env vars
# Support multiple env var names commonly used in docker-compose and deployment.
# Priority: explicit CELERY_BROKER_URL > REDIS_URL (broker DB 0) > default test redis
_redis_url = read_secret("REDIS_URL") or os.getenv("REDIS_URL")
CELERY_BROKER_URL = (
    read_secret("CELERY_BROKER_URL")
    or os.getenv("CELERY_BROKER_URL")
    or ((_redis_url + "/0") if _redis_url else "redis://test-redis:6379/0")
)
# For result backend, accept CELERY_BACKEND_URL or CELERY_RESULT_BACKEND, then REDIS_URL (db 1) fallback
_redis_url_for_backend = _redis_url
CELERY_BACKEND_URL = (
    read_secret("CELERY_BACKEND_URL")
    or read_secret("CELERY_RESULT_BACKEND")
    or os.getenv("CELERY_BACKEND_URL")
    or os.getenv("CELERY_RESULT_BACKEND")
    or (
        (_redis_url_for_backend + "/1")
        if _redis_url_for_backend
        else "redis://test-redis:6379/1"
    )
)

celery_app = Celery(
    "business_operations_tasks", broker=CELERY_BROKER_URL, backend=CELERY_BACKEND_URL
)

# Load beat schedule from environment (deploy config should provide CELERY_BEAT_SCHEDULE_JSON).
# Example value (JSON-encoded):
# {
#   "generate-monthly-invoices": {
#       "task": "business.generate_monthly_invoices",
#       "schedule": {"type": "crontab", "minute": "5", "hour": "0", "day_of_month": "1"}
#   }
# }
# The schedule entries are converted to celery beat schedule format; support only crontab for now.
celery_beat_schedule_json = read_secret("CELERY_BEAT_SCHEDULE_JSON") or os.getenv(
    "CELERY_BEAT_SCHEDULE_JSON"
)
if celery_beat_schedule_json:
    try:
        schedule_cfg = json.loads(celery_beat_schedule_json)
        from celery.schedules import crontab

        beat_schedule = {}
        for name, entry in schedule_cfg.items():
            task = entry.get("task")
            sched = entry.get("schedule", {})
            if sched.get("type") == "crontab":
                # build crontab params
                minute = sched.get("minute", "0")
                hour = sched.get("hour", "0")
                day_of_month = sched.get("day_of_month", "*")
                month_of_year = sched.get("month_of_year", "*")
                day_of_week = sched.get("day_of_week", "*")
                beat_schedule[name] = {
                    "task": task,
                    "schedule": crontab(
                        minute=minute,
                        hour=hour,
                        day_of_month=day_of_month,
                        month_of_year=month_of_year,
                        day_of_week=day_of_week,
                    ),
                }
            else:
                # unsupported schedule type - skip
                continue
        if beat_schedule:
            celery_app.conf.beat_schedule = beat_schedule
    except Exception:
        # ignore if schedule parsing fails; deploy config may not provide schedule
        pass


@celery_app.task(name="business.generate_monthly_invoices")
def generate_monthly_invoices(
    cycle: str = None, mongodb_uri: str = None, mongodb_db: str = None
):
    logger.info(
        "Task generate_monthly_invoices called with cycle=%s mongodb_uri=%s mongodb_db=%s",
        cycle,
        bool(mongodb_uri),
        mongodb_db,
    )
    """Celery task to generate invoices for a given billing cycle.

    This is synchronous to keep Celery compatibility; it instantiates the async BillingService and runs the coroutine via asyncio.

    Accepts optional `mongodb_uri` and `mongodb_db` to let the task create its own AsyncIOMotorClient inside the task's event loop
    (useful for tests to avoid cross-event-loop Motor client usage). If not provided, the task will attempt to read
    `MONGODB_URI` and `MONGODB_DB` from the environment and use them.
    """
    if cycle is None:
        cycle = datetime.now().strftime("%Y-%m")

    import asyncio

    async def _run():
        svc = BillingService()
        # If test provided DB details, create a Motor client inside this loop and attach to service
        uri = mongodb_uri or (read_secret("MONGODB_URI") or os.getenv("MONGODB_URI"))
        dbname = mongodb_db or (read_secret("MONGODB_DB") or os.getenv("MONGODB_DB"))
        if uri and dbname:
            try:
                logger.info(
                    "Task creating Motor client inside worker: uri=%s dbname=%s",
                    uri,
                    dbname,
                )
                from motor.motor_asyncio import AsyncIOMotorClient

                client = AsyncIOMotorClient(uri)
                svc.db = client[dbname]
            except Exception as e:
                logger.exception(
                    "Failed to create Motor client inside Celery task: %s", e
                )
                # If motor isn't available or connection fails, fall back to letting BillingService try dependency
                pass
        # In production, we'd let the service obtain the DB via dependencies. Here we just call the async method.
        logger.info(
            "Task calling BillingService.generate_invoices_for_billing_cycle for cycle=%s",
            cycle,
        )
        res = await svc.generate_invoices_for_billing_cycle(cycle)
        logger.info(
            "Task BillingService.generate_invoices_for_billing_cycle completed: %s",
            bool(res),
        )
        return res

    loop = asyncio.new_event_loop()
    try:
        import time as _time

        start = _time.time()
        try:
            result = loop.run_until_complete(_run())
            # Task success metric
            try:
                from ocr_engine.metrics.observability_core import (
                    task_duration_seconds,
                    task_success_total,
                )

                try:
                    task_success_total.labels(
                        task_name="generate_monthly_invoices"
                    ).inc()
                    task_duration_seconds.labels(
                        task_name="generate_monthly_invoices"
                    ).observe(_time.time() - start)
                except Exception:
                    logger.debug(
                        "Failed to update task metrics for generate_monthly_invoices",
                        exc_info=True,
                    )
            except Exception:
                pass
        except Exception:
            # Task failure metric
            try:
                from ocr_engine.metrics.observability_core import (
                    task_duration_seconds,
                    task_failure_total,
                )

                try:
                    task_failure_total.labels(
                        task_name="generate_monthly_invoices"
                    ).inc()
                    task_duration_seconds.labels(
                        task_name="generate_monthly_invoices"
                    ).observe(_time.time() - start)
                except Exception:
                    logger.debug(
                        "Failed to update task failure metrics for generate_monthly_invoices",
                        exc_info=True,
                    )
            except Exception:
                pass
            raise
    finally:
        loop.close()

    logger.info("Task generate_monthly_invoices completed for cycle=%s", cycle)
    return result


@celery_app.task(name="business.retry_due_invoices")
def retry_due_invoices_task(
    max_retries: int = None, mongodb_uri: str = None, mongodb_db: str = None
):
    logger.info(
        "Task retry_due_invoices called max_retries=%s mongodb_uri=%s mongodb_db=%s",
        max_retries,
        bool(mongodb_uri),
        mongodb_db,
    )
    """Celery task wrapper to call BillingService.retry_due_invoices synchronously in a new event loop."""
    import asyncio

    async def _run():
        svc = BillingService()
        # If test provided DB details, create a Motor client inside this loop and attach to service
        uri = mongodb_uri or (read_secret("MONGODB_URI") or os.getenv("MONGODB_URI"))
        dbname = mongodb_db or (read_secret("MONGODB_DB") or os.getenv("MONGODB_DB"))
        if uri and dbname:
            try:
                logger.info(
                    "retry_due_invoices: creating Motor client inside worker: uri=%s dbname=%s",
                    uri,
                    dbname,
                )
                from motor.motor_asyncio import AsyncIOMotorClient

                client = AsyncIOMotorClient(uri)
                svc.db = client[dbname]
            except Exception:
                logger.exception(
                    "retry_due_invoices: failed to create Motor client inside Celery task"
                )
                pass
        logger.info("retry_due_invoices: calling BillingService.retry_due_invoices")
        res = await svc.retry_due_invoices(max_retries=max_retries)
        logger.info(
            "retry_due_invoices: BillingService.retry_due_invoices completed: %s",
            bool(res),
        )
        return res

    loop = asyncio.new_event_loop()
    try:
        import time as _time

        start = _time.time()
        try:
            result = loop.run_until_complete(_run())
            try:
                from ocr_engine.metrics.observability_core import (
                    task_duration_seconds,
                    task_success_total,
                )

                try:
                    task_success_total.labels(task_name="retry_due_invoices").inc()
                    task_duration_seconds.labels(
                        task_name="retry_due_invoices"
                    ).observe(_time.time() - start)
                except Exception:
                    logger.debug(
                        "Failed to update task metrics for retry_due_invoices",
                        exc_info=True,
                    )
            except Exception:
                pass
        except Exception:
            try:
                from ocr_engine.metrics.observability_core import (
                    task_duration_seconds,
                    task_failure_total,
                )

                try:
                    task_failure_total.labels(task_name="retry_due_invoices").inc()
                    task_duration_seconds.labels(
                        task_name="retry_due_invoices"
                    ).observe(_time.time() - start)
                except Exception:
                    logger.debug(
                        "Failed to update task failure metrics for retry_due_invoices",
                        exc_info=True,
                    )
            except Exception:
                pass
            raise
    finally:
        loop.close()

    logger.info("Task retry_due_invoices completed")
    return result


# No schedule hardcoded in this module; deploy should set CELERY_BEAT_SCHEDULE_JSON in docker-compose or k8s.
