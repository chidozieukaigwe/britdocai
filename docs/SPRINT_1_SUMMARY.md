Sprint 1 Summary — Billing Refactor (feature/billing-refactor)

Overview

Sprint goals (as scoped):
- Harden billing flows and add core billing features: immediate overage handling, invoice generation, dunning/retry flow.
- Add Celery integration for monthly invoice generation and move beat schedule into deploy configuration (guidance + test coverage).
- Add unit/integration tests and ensure all unit tests pass.

Work completed

1. Billing core
   - Implemented immediate overage recording and invoice generation paths. `SubscriptionService.record_overage` will trigger invoice generation when `BILLING_OVERAGE_POLICY=immediate` and `BILLING_ENABLED=true`.
   - Implemented `BillingService.generate_invoice` and `BillingService.generate_invoices_for_billing_cycle` (invoice creation, idempotency checks to avoid duplicates).

2. Dunning / Retry
   - Added `_attempt_charge_invoice` and `retry_due_invoices` in `src/business_operations/services/billing_service.py` to attempt charging 'due' invoices and record payment attempts.
   - Payment flow is pluggable via `PaymentGateway`/`get_default_gateway` and can be swapped to Stripe or a stub for tests.

3. Celery integration and testing
   - Created `src/business_operations/tasks/celery_tasks.py` with a `business.generate_monthly_invoices` task. The task creates an AsyncIOMotorClient in the worker loop when env vars are present to avoid cross-event-loop Motor usage.
   - Wrote an integration test that runs an in-process Celery worker (`tests/integration/business_operations/test_celery_worker_live_integration.py`) and verifies invoice persistence in MongoDB.
   - Updated `docker-compose.test.yml` worker/beat settings for test container scenarios (PYTHONPATH and `-A module:app` form) to improve container worker discovery when used.

4. Tests
   - Unit tests added/updated:
     - `tests/unit/business_operations/test_overage_immediate.py` — ensures immediate overage triggers invoice generation (robust mocking).
     - `tests/unit/business_operations/test_billing_idempotency.py` — idempotency checks for invoice generation.
     - `tests/unit/business_operations/test_billing_retry.py` — tests retry/dunning logic for success and failure.
   - Integration test:
     - `tests/integration/business_operations/test_celery_worker_live_integration.py` — in-process worker test; passed in CI-runner.

Test outcomes (local CI test-runner)
- Focused tests for Sprint 1 changes: passed.
- Full unit suite was previously run and passed in an earlier gating step.

Decisions & rationale

Should Celery beat schedule live in code or in deployment config?
- Recommendation: Keep the schedule in deployment config (Celery beat/ord scheduler or orchestration platform) rather than hard-coding it inside application code.

Reasons / Impact analysis

1) Operational flexibility (Deployment-time control)
   - Leaving schedule in code couples scheduling to application releases. Changing cron/timing requires a code change and redeploy.
   - Moving to deploy config (docker-compose, Kubernetes CronJob, or external scheduler) allows ops to change timing without code changes (faster, safer).

2) Separation of concerns
   - App code should implement business logic (what to run) and not policy about when to run it. Deployment config belongs to ops.
   - Keeping schedule in code introduces hidden operational behavior in the codebase, making reasoning and testing harder.

3) Testing and local development
   - A schedule in code can be useful for quick local experiments but makes tests brittle if beat is enabled in test containers.
   - For CI, scheduling should be disabled so tests control when tasks run (we used an in-process worker for deterministic integration tests).

4) Reliability and single source of truth
   - In production multiple workers/instances may be running; relying on a beat embedded in a service risks multiple schedulers running if not carefully orchestrated.
   - Deployment-level beat (single beat service or platform scheduler) ensures a single, managed scheduler instance.

5) Security and governance
   - Scheduling in code increases risk of accidental run in non-production environments.
   - Deployment config can include additional guarding (secrets, internal networks) and be managed with environment-specific values.

6) Observability and change audit
   - Ops changes to schedules can be audited in deployment manifests or infrastructure-as-code; code-based schedules require code review and deploy logs for changes.

When leaving schedule in code is acceptable
- Small prototypes or feature flags where quick iteration is more valuable than operational hygiene.
- Short-term: keeping commented example beat config in `celery_tasks.py` is fine, but the active schedule should be deployed via config.

Minimal migration approach
- Keep an example schedule in `src/business_operations/tasks/celery_tasks.py` as comments only.
- Add a deploy config (example `docker-compose.celery.yml` or Kubernetes CronJob) with the desired crontab for production.
- Disable beat by default in app containers; run a dedicated beat service in production.

Sprint 1 wrap-up / next steps
- Optional: add a small integration test that validates `retry_due_invoices(max_retries=...)` respects the max_retries parameter (low priority).
- Create a `docker-compose.celery.yml` snippet or Kubernetes CronJob manifest to be used by ops to schedule `business.generate_monthly_invoices` on the 1st of the month.
- Prepare a short runbook for ops: how to run the Celery worker, start beat, and manually trigger invoice generation (already covered in docs/CELERY_BILLING.md).

Files committed in this sprint (high-level)
- src/business_operations/tasks/celery_tasks.py (task implementation)
- src/business_operations/services/billing_service.py (dunning/retry addition)
- tests/unit/... (new unit tests)
- tests/integration/... (in-process Celery worker integration test)
- docs/CELERY_BILLING.md (existing guidance)
- docs/SPRINT_1_SUMMARY.md (this file)

If you'd like, I can now produce the deploy snippet (docker-compose or k8s CronJob) and commit that as an optional artifact — otherwise I'm done with Sprint 1 and can open a PR/prepare merge notes.


