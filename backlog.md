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
- Revert temporary debug logging added during investigation across services (auth, token_service, orchestrator, pdf processor, etc.) — not-started
- Revert Debug Logs: remove noisy logger.debug changes introduced during debugging across repo

- Create BetterStack dashboards using saved AI prompts once production URLs are live (use `monitoring/dashboards/AI_prompts.md`). — not-started

- Reintroduce staged commit checks (run `pre-commit` on `git commit`) — low priority
- Re-enable strict pre-push behavior (abort push on pre-commit failures) — low priority


## Production Readiness — TODOs (prioritized)

These items were identified during a deep-dive review and should be completed before a live production rollout.

P0 (must-do before go-live):

- Move secrets to GitHub Environment secrets and ensure `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `SECRET_KEY`, `MONGODB_URI`, `REDIS_URL`, and credentials are not stored in plaintext or env files. Use `scripts/migrate_secrets_to_env.sh` to migrate values into repository Environments for CI/runtime injection.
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

Put SECRET*KEY, STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET, MONGODB_URI, REDIS_URL, REDIS_PASSWORD, AWS*\* into GitHub Environment secrets and inject into runtime via CI/deploy scripts. Confirm `get_config()` reads secrets properly and `SECRET_KEY` passes validation.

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

Secrets: Use GitHub Environment secrets (repository Environments) and move all runtime keys (DB, Stripe, webhook secrets) into them using the migration script; verify scoped access and rotation procedures for repository secrets.
CI/CD: Add pipeline steps to build Dockerfile.prod, run tests, inject secrets from GitHub Environment secrets, and deploy to prod with safe rollbacks.
Observability: Enable metrics (Prometheus), structured logs, distributed tracing, and Sentry; add alerts for errors, webhook verification failures, and billing failures.
Security: Enforce TLS, HSTS, strict CORS, rate limits, vulnerability scans, dependency checks, and secret scanning in CI.
Billing ops: Expose admin reconcile endpoints (retry, mark-paid), audit logs, and test manual reconciliation workflows.
Webhook rotation: Add DB migration and handler support for multiple webhook secrets; document and test rotation runbook.
Testing: Run unit/integration/true-e2e suites and smoke tests; add Stripe-signed webhook tests (CLI or fixtures) in CI.
Capacity: Perform load and spike tests, size workers/DB, and configure autoscaling / resource limits.
Runbooks: Write playbooks for incidents (payment failures, webhook issues, DB failover, secret compromise) and test rehearsals.
Migrations: Add and test data migrations (webhook secret migration, invoice state changes) and verify rollback procedures.

Critical gaps (assessment)

- Image supply-chain hardening: add automated image vulnerability scanning (e.g. Trivy/Clair), add an image signing/attestation step, and define artifact retention policies in your registry.
- Infrastructure as code (IaC): codify server and infra provisioning (Terraform/CloudFormation) or adopt a managed platform (k8s) to replace ad-hoc SSH/docker-compose deployments.
- Backup & restore verification: create and test documented restore procedures for MongoDB, Redis snapshots, and object storage; add automated restore tests to CI where feasible.
- Environment protections: configure GitHub Environment approval/reviewer gates and verify secret scoping for `production` and `true-e2e` environments.
- Supply-chain & dependency checks: add CI steps for vulnerability scanning, SBOM generation, and dependency policy enforcement (Snyk/OSV or similar), in addition to existing dependency checks.

## Pending CI / Deploy tasks (from recent iteration)

- Run non-dry secrets migration using `scripts/migrate_secrets_to_env.sh` (confirm and apply values to GitHub `production` environment). — not-started
- Verify secrets in GitHub UI (Repository → Settings → Environments → production → Secrets) and rotate any long-lived test tokens (including removing `GITHUB_TOKEN` from local `.env` and creating a scoped PAT if needed). — not-started
- Populate missing production values in repository `.env` (complete the `.env` so migration sets all required secrets). — not-started
- Provision and register a self-hosted runner (use `scripts/install-runner.sh` and follow `docs/SELF_HOSTED_RUNNER.md`) to run `true_e2e`. — not-started
- Run `true_e2e` on the self-hosted runner and verify artifacts; iterate until green. — not-started
- Confirm CI `deploy_secrets` and `deploy` jobs receive environment-scoped secrets and perform a controlled deploy to staging/production. — not-started

## PR tasks — Close P0 CI/CD gaps (PR-ready)

Below are small, reviewable PRs that address the high-priority CI/CD production gaps uncovered in the assessment. Each entry includes a suggested PR title, concise description, files/areas to change, and an estimate.

- PR: "ci: migrate secrets to GitHub Environments (migration prep)"
  - Description: Add a non-destructive secrets migration job and documentation to migrate runtime secrets from local `.env` to GitHub Environment secrets. Ensure CI workflows can read environment-scoped secrets and document verification steps.
  - Files/areas: `scripts/migrate_secrets_to_env.sh`, `docs/SECRETS_MIGRATION.md`, CI workflows (`.github/workflows/ci-deploy.yml`) to source secrets from GitHub Environments for deploy jobs.
  - Estimate: 1 day

- PR: "infra: provision self-hosted runner automation + register guide"
  - Description: Add an opinionated runner setup script and a step-by-step guide to provision and register a self-hosted runner for `true-e2e`. Include systemd unit and minimal hardening steps in the docs.
  - Files/areas: `scripts/install-runner.sh`, `docs/SELF_HOSTED_RUNNER.md`, example systemd unit in `scripts/`.
  - Estimate: 1 day

- PR: "ci: add GitHub Environment protections and gating checklist"
  - Description: Add documentation and a small workflow that verifies required Environments exist (`production`, `true-e2e`) and their protection rules (approvers). Optionally add a workflow job which fails if protections are not configured in repo settings to prevent accidental un-gated deploys.
  - Files/areas: `docs/DEPLOYMENT.md`, new workflow `.github/workflows/ensure-environments.yml` (optional), updates to `true-e2e.yml`/`ci-deploy.yml` to highlight required reviewers.
  - Estimate: 0.5 day

- PR: "ci: add image vulnerability scanning and SBOM generation"
  - Description: Integrate a quick image/vulnerability scan step (Trivy) and produce an SBOM (cyclonedx or SPDX) as part of `build_and_test` job; fail builds on critical vulnerabilities by policy. Upload SBOM as build artifact.
  - Files/areas: `.github/workflows/ci-deploy.yml`, add `trivy` install/scan steps, artifact upload instructions.
  - Estimate: 1 day

- PR: "app: finalize Dockerfile.prod and ensure CI builds production image"
  - Description: Create `Dockerfile.prod` (no `--reload`, Gunicorn + Uvicorn workers), update `docker-compose.prod.yml` references, and make the CI `build` step explicitly build/push the `:prod`/tagged image used by deploy jobs.
  - Files/areas: `Dockerfile.prod`, `docker-compose.prod.yml`, `.github/workflows/ci-deploy.yml` build step.
  - Estimate: 0.5–1 day

- PR: "infra: add MongoDB backup restore tests and verify replica set config"
  - Description: Add CI job or scheduled workflow to run a restore-to-temp instance using latest backup and run a smoke query to verify restore. Add documentation for failover and replica set setup or validate managed DB usage.
  - Files/areas: `.github/workflows/mongo-backup.yml` (extend), `scripts/mongo_backup.sh`, `docs/MONGO_BACKUP_runbook.md`.
  - Estimate: 1–2 days

- PR: "ci: add dependency & supply-chain checks (SBOM, OSV, dependency-scan)"
  - Description: Add tooling to generate SBOM, run dependency vulnerability checks (OSV/Snyk/Dependabot alerts), and fail CI on policy violations. Prefer lightweight checks in the short-term.
  - Files/areas: `.github/workflows/ci-deploy.yml`, `.github/workflows/lint-workflows.yml` (new job), docs.
  - Estimate: 1 day

These PRs are intentionally small and focused so they can be reviewed and landed incrementally. After landing the secrets migration and runner provisioning PRs, run a controlled non-dry migration and register the runner to validate `true-e2e` runs end-to-end.

## Observability — Metrics Dashboard (BetterStack + Grafana)

Goal: provide a lightweight, repeatable observability stack and dashboards that surface critical auth, billing, and pipeline health metrics. Prefer declarative dashboards (JSON) stored in the repo so they can be provisioned automatically in CI/CD or via Terraform/Helm.

Core deliverables:

- **Collector + Metrics Backend**: run a lightweight collector (Vector) to scrape `/metrics` from the API and forward to a managed metrics backend (BetterStack). Provide example collector config and a small `docker-compose` service for local/staging runs.
- **Grafana**: provision dashboards and an alerting channel. Store dashboard JSON in `deploy/grafana/dashboards/` and a provisioning file to auto-load dashboards on container start.
- **Dashboards**: create focused panels and alerts for:
  - `auth_requests_total{outcome}` (success/failure) and rate heatmap
  - `auth_token_creation_seconds` histogram (p50/p95/p99) per `token_type`
  - Webhook delivery/success rate and `stripe_webhook_verification_failures_total`
  - Celery task failure/success rates and queue latency
  - Invoice processing pipeline job latency and completion rates
  - Quota/usage metrics and feature-gating denials
- **Alerts & recording rules**:
  - Recording rules for P99/P95 auth/token latencies to speed up queries
  - Alerts: auth failure spike, token latency > threshold, webhook verification spike, Celery failure rate > threshold, sustained queue backlogs
  - Configure alert receivers (Slack/PagerDuty/email). Document alert severity and runbook links in alerts.
- **Dashboards as code**: commit Grafana JSON + provisioning configs and add a CI job to validate/preview dashboards (Grafana API validation or `grafana-toolkit`).

Actionable tasks (backlog items):

- Add `deploy/observability/collector.yml` and `deploy/observability/docker-compose.collector.yml` (run Vector or similar to scrape `http://test-api:8000/metrics` for test/dev). — not-started
- Add `deploy/grafana/provisioning` and example dashboards for auth and pipeline. — not-started
- Add recording rules for latency buckets and a small `recording_rules.yml`. — not-started
- Add CI job to validate provisioning of dashboards and a smoke check that queries the metrics backend (BetterStack or similar) for key metrics after deploy. — not-started
- Add documentation and runbooks for alert triage and SLO definition (p50/p95 target for token creation, auth success rate SLO). — not-started

Finalizing in-app observability (what to complete in app):

- Ensure `auth_requests_total`, `auth_token_creations_total`, and `auth_token_creation_seconds` are registered at bootstrap and exposed on `/metrics` (already added; verify in CI). — in-progress
- Add labels/tags where needed: `token_type`, `outcome`, `user_tier`, `route` where feasible to allow slicing in dashboards. — in-progress
- Add histogram buckets tuned to realistic latencies (e.g., [0.005,0.01,0.05,0.1,0.5,1.0,2.5]) for token creation and pipeline stages. — not-started
- Add unit and e2e tests that assert metric presence and basic increments (done for auth counters/histogram). — done
- Add a small `/metrics/health` smoke route or health check that validates metrics exposition for monitoring/compose healthchecks. — not-started

Estimate & owners (suggested):

- Prometheus + Grafana docker-compose + dashboards: 2 days — Owner: Observability lead
- Recording rules and alerting + runbooks: 2 days — Owner: Observability lead + on-call
- App instrumentation finalization (buckets + labels): 1 day — Owner: Backend engineer
- CI dashboard validation and provision automation: 1 day — Owner: CI engineer

Why this helps:

- Declarative dashboards let us ship observability with the codebase and review changes in PRs.
- Recording rules reduce query cost and improve alert reliability.
- Automated provisioning ensures dev/staging mirrors production visuals and reduces drift.

### Production-critical observability (minimal)

Purpose: ship the absolute minimum required to operate safely in production and to detect high-severity incidents quickly. These P0 items should be implemented in the app before launch; tooling (Grafana/Prometheus deployment) can follow once the app exposes and documents the metrics.

Minimum required items (P0):

 - **Expose `/metrics` reliably in production** and ensure it's reachable only on the internal network or behind auth/ACLs. Use OpenMetrics/text format so collectors can scrape it.
- **Register a small set of critical metrics** in the app at bootstrap:
  - `auth_requests_total{outcome}` (success|failure)
  - `auth_token_creation_seconds` histogram (with sensible buckets)
  - `webhook_verification_failures_total`
  - `pipeline_job_duration_seconds` histogram (key pipeline stages)
- **Sentry (errors & traces)**: ensure Sentry DSN is configurable and enabled in production (with appropriate sampling) to capture exceptions and service errors.
- **Basic alerts / recording rules** (can be staged in Prometheus rules later):
  - Alert on auth failure rate spike (e.g., > 5% failures sustained 5m)
  - Alert on token latency P99 above threshold (e.g., > 1s)
  - Alert on webhook verification failure spike
  - Alert on Celery task failure rate or queue backlog increase
- **Structured logs with correlation id**: ensure requests include a trace or request-id header and that the tracer is attached so logs and Sentry errors can be correlated.
- **Health checks**: include readiness and liveness endpoints that verify connectivity to DB and Redis; ensure these are used by orchestration to avoid routing traffic to degraded instances.

Notes:

- Implement these metrics and Sentry integration in app code first; once stable, scaffold a collector and Grafana dashboards (dev/staging) to visualize them.
- Keep dashboards and alert rules declarative in the repo so they can be reviewed and provisioned by automation.
