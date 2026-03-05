# Project Backlog

This file will be the central backlog for assigning and tracking work items related to the project.

Created: 2026-03-03

## How to use

- Add tasks as short, actionable items.
- Include an owner and an estimate as needed.
- Keep this file lightweight — use the `manage_todo_list` tool for programmatic tracking.

## High-priority tasks

- CI: run E2E gating metrics — not-started
- Admin API RBAC tests — not-started
- Audit/logging verification tests — not-started

## Backlog (other items)

- E2E negative/clear tests
- Subscription metadata migration
- Prometheus: add histograms/labels
- Docs/OpenAPI + README update
- Concurrency/atomicity tests
- Idempotency & dedupe protection

## Production Readiness — TODOs (prioritized)

These items were identified during a deep-dive review and should be completed before a live production rollout.

P0 (must-do before go-live):

- Move secrets to a managed secret store and ensure `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `SECRET_KEY`, `MONGODB_URI`, `REDIS_URL`, and credentials are not stored in plaintext or env files.
- Deploy MongoDB as a replica set or use a managed MongoDB (Atlas) with backups; ensure indexes created at bootstrap succeed and transactions are supported where required.
- Restrict CORS origins in production (`app/main.py` currently allows `*`).
- Confirm TLS termination and that proxies preserve raw request body and `Stripe-Signature` header.

P1 (high priority):

- Support webhook secret rotation (accept multiple/sequential secrets or provide a short maintenance window pattern); implement multi-secret verification or dual-secret acceptance for a rotation window.
- Replace dev-only `--reload` usage in production Docker image; ensure `Dockerfile.prod` exists and `docker-compose.prod.yml` references production image/command.
- Configure Redis with authentication and ensure rate-limiter and quota middleware operate securely; decide fail-open vs fail-closed policy and document it.
- Configure Celery workers and beat schedule securely; ensure broker/backends are production-grade (persistent Redis or other broker) and Celery tasks are idempotent where required.
- Enable Sentry/monitoring and add alerts for: webhook signature failures, repeated `invoice.payment_failed`, DB connectivity, Celery task failures, and quota subsystem errors.

P2 (medium priority / iterative):

- Add DB-level safeguards or a processed-events collection with unique indexes for webhook idempotency (optional enhancement beyond code-level checks).
- Implement dunning and richer billing/retry/dunning policies; provide manual reconcile admin endpoints and audit flows.
- Add automated backups and a documented restore procedure for MongoDB, Redis snapshots, and object storage.

Notes:

- Many of the mitigations above are documented in `docs/PRODUCTION_STRIPE_WEBHOOKS_AND_ROLLOUT.md` and `docs/DEVELOPER_BILLING_GUIDE.md` — review those when planning rollouts.
- I can split these into individual issues/PRs and open them if you want.

---

If you'd like, I can open PR(s) for items in this backlog and assign reviewers.

Production readiness checklist (actionable)

Secrets & env:

Put SECRET*KEY, STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET, MONGODB_URI, REDIS_URL, REDIS_PASSWORD, AWS*\* into your secret manager and inject into runtime (k8s secrets, Docker Swarm secrets, or environment from CI).
Confirm get_config() reads secrets properly and SECRET_KEY passes validation.

Database:

Deploy MongoDB as replica set (or use managed MongoDB Atlas) with TLS, users, and backups.
Ensure mongo-init scripts set user and enable replication if running self-hosted; validate startup index creation runs successfully.
Add backup schedule and test restore.

App server / image:

Use production-ready Dockerfile.prod without --reload; use Gunicorn with Uvicorn workers or uvicorn with multiple workers behind proxy.
Ensure docker-compose.prod.yml references correct Dockerfile and secrets.

Network & TLS:

Terminate TLS at load balancer/proxy; ensure Stripe-Signature header and raw body are preserved to application.
Restrict CORS_ORIGINS to known frontends.

Observability & SLO:

Enable Sentry DSN, configure sampling & error alerts.
Expose Prometheus metrics and create dashboards: webhook rate, payment success rate, invoice failures, quota denials, Celery task failures.
Create PagerDuty/SMS alerting for critical failures.

Billing & Stripe:

Add a small migration to support rotating webhook secrets or accept multiple secrets.
Verify webhook endpoint in Stripe dashboard and test signed events.
Add manual reconcile admin endpoints for invoice retry and forced mark-paid (already partly available).
Document and test secret rotation runbook (docs added).

Workers:

Configure Celery workers, beat schedule, and ensure persistent result backend if needed.
Ensure Celery tasks have proper concurrency limits and connection pooling for Motor.

Security:

Enable and test auth middleware or ensure route-level dependencies cover all admin endpoints.
Run dependency vulnerability scan, and Snyk/bandit static checks if required.
