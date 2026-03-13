### Sentry Alerting Playbook

Purpose

- Provide concise, actionable alert definitions and where they map into code. Use Sentry Metric Alerts for rate/latency conditions and Issue Alerts for recurring exceptions.

High-value alert types (recommended)

1. Billing failure rate spike (Metric Alert)
   - Why: payment gateway or billing flow regression impacts revenue.
   - Trigger: `payment_attempts_total{outcome="failure"}` failure rate > 5% of attempts sustained for 5 minutes (adjust thresholds per baseline).
   - Where emitted: `src/business_operations/services/billing_service.py` (calls `sentry_metrics.inc_payment_attempts_total`).
   - Playbook: inspect Sentry issues from `billing_service`, review gateway logs, check retry/dunning job status, temporarily pause billing retries if external gateway failing, page billing owner.

2. Webhook verification failure spike (Metric Alert)
   - Why: broken integration with Stripe/third-party or replay/abuse causing signature failures.
   - Trigger: `webhook_verification_failures_total` rate > X/min for 5 minutes.
   - Where emitted: `src/business_operations/api/v1/business_operations.py` and `src/business_operations/services/webhook_service.py` (calls `inc_webhook_verification_failures_total`).
   - Playbook: check recent webhook payloads, Stripe dashboard for delivery status, rotate webhook secret if compromised, add temporary filter or backoff.

3. Ingress 5xx spike (Metric Alert)
   - Why: widespread server errors cause customer impact.
   - Trigger: 5xx rate > threshold (e.g., 1% of requests) sustained 5m, or absolute count > baseline.
   - Where observed: request handling — middleware and Sentry release+issues (many 5xx exceptions reported).
   - Playbook: identify top Sentry Issues, check recent deploys/releases, roll back if correlated, scale replicas if resource constrained.

4. Auth failure rate or token latency regression (Metric Alert)
   - Why: authentication regressions cause sign-in failures and user friction.
   - Trigger: `auth_requests_total{outcome="failure"}` spike OR `auth_token_creation_seconds` p95 above threshold.
   - Where emitted: `src/user_management/services/auth_service.py` (calls `inc_auth_requests_total`, `record_auth_token_creation_seconds`).
   - Playbook: validate identity provider, inspect logs and Sentry traces, revert recent changes in auth code paths.

5. Worker task failure surge & queue backlog (Metric Alert)
   - Why: background processing failures cause delayed or missing downstream work.
   - Trigger: `task_failure_total` spike or queue backlog metric > threshold.
   - Where emitted: `src/business_operations/tasks/celery_tasks.py` (calls `inc_task_failure_total`, `inc_task_success_total`, `record_task_duration_seconds`).
   - Playbook: inspect failing task type, check dependency outages (DB, object storage), pause ingest or retry strategy, scale workers.

6. Storage / object upload failure (Metric Alert)
   - Why: S3/MinIO failures block uploads.
   - Trigger: storage upload failure rate spike.
   - Where emitted: code paths that record storage errors (search for storage upload exception handlers and `sentry_metrics` usage).

7. Database connectivity / index creation errors (Issue Alert)
   - Why: DB issues cause broad failure surface.
   - Trigger: recurring exceptions referencing connection errors or index creation failures.
   - Where emitted: DB access code; see `src/ocr_engine/config/app_bootstrap/initializers/monitoring.py` (bootstrap checks) and DB usage across services.
   - Playbook: check MongoDB instance health, replica set status, connection pools, and redeploy if necessary.

Mapping to Sentry API types

- Metric Alerts: for thresholds/rate/latency metrics (use Sentry Metric Alert endpoints).
- Issue Alerts (Project-level): for recurring exceptions and Sentry Issues (use issue alert rules).

Suggested alerting actions (notification targets)

- Email distribution for P0 billing/webhook alerts (primary notification channel for this project). PagerDuty/Slack integrations are currently N/A.
- Email for lower-severity alerts (auth latency regression) with paging disabled.

Deployed dashboards & alerts

- Dashboards deployed: Service Overview (74310), Billing Overview (73347), Webhooks Overview (73346), Ingress / API Overview (73348).
- Alerts created/updated (project-level): Auth token latency regression (452823), Ingress 5xx spike (452818), Billing failure rate spike (452819), Webhook verification failure spike (452820), Worker task failure surge (452821), Latency spike fallback (455001).

Runbook links & cross-references

- Alert triage & response: `docs/monitoring/alerting_runbook.md`
- Observability guide: `docs/OBSERVABILITY_METRICS.md`

Next practical steps

1. Add these alert templates to repo as declarative JSON/YAML for review.
2. Provide a small bootstrap script to create/update rules via Sentry API (use SENTRY_API_TOKEN and org/project slugs). Keep the script idempotent (list → create if missing → update if mismatched).
3. Add CI check in deployment to validate that Sentry project/organization config exists and a smoke alert exists (non-fatal event).
