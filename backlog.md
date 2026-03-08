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
- Add a more specific POST/critical-path check to `scripts/canary_smoke_test.sh` tailored to app endpoints. — not-started
- Expand the lint workflow to run on all YAML files in the repo (not just workflows) and/or add additional linters (YAML syntax, super-linter). — not-started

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
- Triage integration warnings (e.g. "Infrastructure not initialized") observed in test runs and prepare a deploy plan including secret creation steps and verification — not-started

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

/////////////

Secrets: Provision a secrets manager (Vault/Secrets Manager) and move all runtime keys (DB, Stripe, webhook secrets) into it with CI/infra integration and automated rotation.
Payments: Configure Stripe production keys, verify webhook endpoint in Dashboard, test signed events, and enable idempotent customer/payment flows. — done
Database: Run Mongo as a replica set (managed or self-hosted), enable automated backups, and test restores and failover. — done
CI/CD: Add pipeline steps to build Dockerfile.prod, run tests, inject secrets from the secrets manager, and deploy to prod with safe rollbacks.
Observability: Enable metrics (Prometheus), structured logs, distributed tracing, and Sentry; add alerts for errors, webhook verification failures, and billing failures.
Security: Enforce TLS, HSTS, strict CORS, rate limits, vulnerability scans, dependency checks, and secret scanning in CI.
Billing ops: Expose admin reconcile endpoints (retry, mark-paid), audit logs, and test manual reconciliation workflows.
Webhook rotation: Add DB migration and handler support for multiple webhook secrets; document and test rotation runbook.
Testing: Run unit/integration/true-e2e suites and smoke tests; add Stripe-signed webhook tests (CLI or fixtures) in CI.
Capacity: Perform load and spike tests, size workers/DB, and configure autoscaling / resource limits.
Runbooks: Write playbooks for incidents (payment failures, webhook issues, DB failover, secret compromise) and test rehearsals.
Migrations: Add and test data migrations (webhook secret migration, invoice state changes) and verify rollback procedures.

## Pending CI / Deploy tasks (from recent iteration)

- Run non-dry secrets migration using `scripts/migrate_secrets_to_env.sh` (confirm and apply values to GitHub `production` environment). — not-started
- Verify secrets in GitHub UI (Repository → Settings → Environments → production → Secrets) and rotate any long-lived test tokens (including removing `GITHUB_TOKEN` from local `.env` and creating a scoped PAT if needed). — not-started
- Populate missing production values in repository `.env` (complete the `.env` so migration sets all required secrets). — not-started
- Provision and register a self-hosted runner (use `scripts/install-runner.sh` and follow `docs/SELF_HOSTED_RUNNER.md`) to run `true_e2e`. — not-started
- Run `true_e2e` on the self-hosted runner and verify artifacts; iterate until green. — not-started
- Confirm CI `deploy_secrets` and `deploy` jobs receive environment-scoped secrets and perform a controlled deploy to staging/production. — not-started
