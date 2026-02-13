Celery billing tasks

This document explains how to run the billing periodic task locally and in CI.

Files:
- `src/business_operations/tasks/celery_tasks.py` - Celery task to generate monthly invoices.

Local quickstart

1. Start Redis (broker/backend) and other services used by tests (if running in Docker use the existing `docker-compose.test.yml`).

2. Run a Celery worker and beat schedule (example):

```bash
# from project root
export CELERY_BROKER_URL=redis://localhost:6379/0
export CELERY_BACKEND_URL=redis://localhost:6379/1
# Start a worker
celery -A src.business_operations.tasks.celery_tasks.celery_app worker --loglevel=info
# In another terminal start beat
celery -A src.business_operations.tasks.celery_tasks.celery_app beat --loglevel=info
```

3. Trigger the task manually (for testing):

```bash
python -c "from src.business_operations.tasks.celery_tasks import generate_monthly_invoices; print(generate_monthly_invoices.delay())"
```

Notes
- The task runs the async `BillingService.generate_invoices_for_billing_cycle` via a synchronous event loop. In production, consider running tasks in an async-compatible worker or using an adapter.
- The example beat schedule is provided as a commented block in `celery_tasks.py`; you should move that into your Celery configuration in production.


