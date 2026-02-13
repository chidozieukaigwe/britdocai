Celery billing tasks

This document explains how to run the billing periodic task locally and in CI, and how to run Celery worker and beat via `docker-compose.celery.yml` in different environments (development, staging, production).

Files:
- `src/business_operations/tasks/celery_tasks.py` - Celery task to generate monthly invoices.
- `docker-compose.celery.yml` - deployment-time compose file to run a dedicated Celery worker and a Celery beat (scheduler).

Why use `docker-compose.celery.yml`?
- Keep scheduling and worker lifecycle separate from the API service.
- Allow ops to run a single beat instance in production while running multiple workers for throughput.
- Easier local development (bring up worker+beat with minimal infra) and portable to CI.

Local development (quickstart)

- Bring up Redis and MongoDB (or use the compose file below which includes minimal infra):

```bash
# from project root
# start worker+beat+infra for local dev
CELERY_BROKER_URL=redis://localhost:6379/0 \
MONGODB_URI=mongodb://localhost:27017/ocr_dev \
MONGODB_DB=ocr_dev \
docker-compose -f docker-compose.celery.yml up --build
```

- The compose file starts three services: `celery-worker`, `celery-beat`, plus optional `redis` and `mongodb` for convenience.
- For development you may set `BILLING_ENABLED=true` and `INTERNAL_API_TOKEN` in a `.env` file or export them in the shell.

Production (recommended)

- In production, do NOT run beat in every application container. Run a single reliable scheduler:
  - Option A: Run `celery-beat` as a single container service (as in this compose file or as a systemd service).
  - Option B: Use your platform scheduler (Kubernetes CronJob, ECS scheduled task, or external job scheduler) to call the task at the intended schedule.

- Example production snippet (docker-compose override or infrastructure manifest):

```yaml
# Example override or ops snippet for production
services:
  celery-worker:
    image: <your-registry>/britdocai:latest
    deploy:
      replicas: 3
    environment:
      - CELERY_BROKER_URL=redis://redis-prod:6379/0
      - MONGODB_URI=mongodb://mongo-prod:27017/ocr_prod
      - MONGODB_DB=ocr_prod
      - REDIS_URL=redis://redis-prod:6379
      - BILLING_ENABLED=true

  celery-beat:
    image: <your-registry>/britdocai:latest
    deploy:
      replicas: 1
    environment:
      - CELERY_BROKER_URL=redis://redis-prod:6379/0
      - MONGODB_URI=mongodb://mongo-prod:27017/ocr_prod
      - MONGODB_DB=ocr_prod
      - BILLING_ENABLED=true
```

- Alternatively, use a platform CronJob (recommended on K8s) to avoid managing beat state.

Triggering the task manually

- You can trigger the task manually in any environment that has access to the message broker:

```bash
# from project root (inside container or environment where broker is accessible)
python -c "from src.business_operations.tasks.celery_tasks import celery_app; celery_app.send_task('business.generate_monthly_invoices', args=('2026-02',))"
```

Best practices and notes

- Use environment variables for configuration; do NOT hardcode schedule inside application code.
- Keep `CELERY_BROKER_URL` and `MONGODB_URI` in secret stores or environment config (e.g., Docker secrets, K8s secrets).
- Prefer starting a single `celery-beat` in production, or use the platform scheduler to avoid duplicate scheduling.
- For local testing and CI, the repo contains `docker-compose.test.yml` which orchestrates minimal infra and allows tests to run deterministically.

Troubleshooting

- If tasks are not picked up, ensure workers and beat use the same `CELERY_BROKER_URL` and can connect to Redis.
- If `motor` or `AsyncIOMotorClient` connection fails in worker, check `MONGODB_URI` and container network connectivity.

EOF
