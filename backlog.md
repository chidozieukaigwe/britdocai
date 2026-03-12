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

## Observability — Sentry-first (summary)

We consolidate observability around Sentry (errors, traces, and Sentry Metrics). Legacy Prometheus/BetterStack helpers and dashboards remain for local experimentation but are deprecated for primary production telemetry. See `docs/OBSERVABILITY_PLAN.md` for the detailed Sentry-first plan.

Key short-term action items (highest priority)

- Audit the repo for remaining Prometheus-style emits and replace them with `sentry_metrics` wrappers (low-cardinality labels). — not-started
- Harden Sentry init across API/workers/CLI (ensure `environment` and `release` are set). — not-started
- Add Sentry request scope enrichment middleware (attach `user_id`, `request_id`, `trace_id`). — not-started
- Add a CI Sentry smoke test (mock or test DSN) to validate metric/event emission in CI. — not-started
- Create alert rules in Sentry for billing, webhook verification failures, ingress 5xx spikes, and worker failure surge. — not-started

Secondary / optional items

- Keep a lightweight local collector/Vector compose profile for dev exploration if needed (optional). — optional
- Maintain a deprecated `monitoring/betterstack/` helper set for labs/experimentation (mark as deprecated). — optional

- Add `docs/OBSERVABILITY_METRICS.md` documenting Sentry metrics tradeoffs and runbook. — not-started

Where to find current materials

- Sentry-first plan and checklist: [docs/OBSERVABILITY_PLAN.md](docs/OBSERVABILITY_PLAN.md)
- Existing but deprecated helpers: `monitoring/betterstack/` and `scripts/betterstack_check.sh` (mark as deprecated; keep for now)

Notes

- Migration rationale: Sentry reduces operational overhead by consolidating errors, traces, and metrics; it also provides an easier CI smoke path with test DSNs.
- If you depend on BetterStack for downstream dashboards, maintain a small bridge/collector temporarily, but treat it as a migration burden to be removed once dashboards are recreated in the target platform.

Suggested next step: I'll open a short-lived branch and (1) run the repo audit to list all remaining Prometheus emits, and (2) prepare a PR replacing the highest-impact emits with `sentry_metrics` wrappers. Confirm if you'd like me to proceed.
