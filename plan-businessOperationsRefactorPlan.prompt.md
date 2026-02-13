Feature-to-tier mapping (current app surface)

Summary:
- The primary billing/usage features live in `src/uk_invoice_processing` and `src/business_operations` packages.
- The app currently tracks: document/page processing, API calls, storage usage, and invoice volume. Volume-of-invoices is the only feature explicitly outside `uk_invoice_processing` and is handled via Billing/Subscription services and the Celery billing task.

Feature -> Tier mapping (current capabilities)
- Free
  - Monthly document quota: 100 documents
  - Limited UI upload / processing
  - API access: minimal (read-only / highly rate-limited)
  - No automatic billing
  - No invoice generation (unless manual/internal admin triggers)

- Starter (example: £29.99/mo)
  - Monthly document quota: 500 documents
  - UI uploads, higher concurrency
  - Basic API access (limited calls/credits)
  - Overage: tracked as pending_overage_amount and billed at end of cycle (Choice A: immediate invoice possible)

- Professional
  - Monthly document quota: 2,000 documents
  - Advanced features (priority processing, larger uploads)
  - API access with higher limits
  - Overage similarly tracked and invoiced

- Business
  - Monthly document quota: 10,000 documents
  - Enterprise features (SLA, bulk APIs)
  - Higher API access thresholds
  - Overage tracking and invoicing

Notes on features outside `uk_invoice_processing`:
- Usage tracking and quota management live under `src/business_operations/services` (UsageTrackingService, SubscriptionService, BillingService).
- The monthly invoice generation is implemented as a Celery task: `business.generate_monthly_invoices` in `src/business_operations/tasks/celery_tasks.py`.
- Admin/internal endpoint: `POST /api/v1/business/internal/billing/generate` (guarded by current user role and optional `X-INTERNAL-TOKEN`).

High-level decisions (validated in earlier discussion)
- BILLING_ENABLED: set to `true` from the start.
- Provide both overage billing strategies (Choice A = immediate invoicing on overage; Choice B = accumulate and invoice monthly) — implement Choice A first and keep Choice B available.
- No public API access until app stability is proven; however provide a rudimentary guarded API for tiers (see API policy options below).
- Add an "internal header" hardening: `X-INTERNAL-TOKEN` validated against env var `INTERNAL_API_TOKEN` for admin endpoints.

Developer testing & code-change policy (NEW - add to workflow)
- Principle: Never change application code solely to make a test pass.
  - Application code must be changed only when the edit fixes a legitimate bug, corrects incorrect logic, or improves an implementation that is inconsistent with the system design.
  - Tests should be adapted to use proper dependency injection, mocking, or test fixtures. The test harness should not drive application design decisions.
- Best-practice guidelines:
  - Prefer dependency injection: design services so tests can inject fake or in-memory dependencies rather than changing app code to accept test-only parameters.
  - Use monkeypatching, fixtures, or test doubles to isolate and control external dependencies (DB, cache, external APIs).
  - Keep production code minimal, idiomatic, and easy to read: follow Pythonic conventions (PEP8, clear function names, docstrings, small functions).
  - If a test requires changing application behavior, open a short design note explaining why the production code change is necessary and how it improves correctness (not just testability).
- Enforcement in workflow:
  - Pull requests must include a checklist item confirming that no production code was modified solely to support tests. If production code was changed, include justification in PR description.
  - During the sprint gating step (before merge to `develop`), run `make test-unit` and inspect any changes to application modules — changes that exist only for tests must be reviewed and reverted or redesigned.

Rudimentary API policy (basic implementation)
- Each tier gets a per-minute/per-day API quota enforced by existing rate-limiting middleware.
- Free tier: limited endpoint access and rate-limited more strictly (e.g., 5 requests/minute). Starter+ tiers: higher limits.
- API credits: store credits/quotas on the `subscriptions` document (`monthly_api_credits`, `api_calls_used`); UsageTrackingService should record `UsageType.API_CALL` and charge if over quota.
- Impact of leaving API as-is: uncontrolled usage & attack surface, test flakiness during refactor. Keep API enabled in code but gate public access via configuration and add authentication & token checks later.

Overage billing and rate-limiting
- Rate-limiting exists in `app/middleware/rate_limiting.py` — apply it to API endpoints; per-user/request-key enforcement with Redis-backed counters.
- Overage billing choices remembered:
  - Choice A (immediate): on quota-exceed event, record overage and immediately generate an invoice or attempt a charge (implemented by `SubscriptionService.record_overage` calling BillingService when `BILLING_OVERAGE_POLICY=immediate`).
  - Choice B (monthly): accumulate pending overage and generate invoice during scheduled monthly run.
- Billing overage tracking: store `pending_overage_amount` and `pending_overage_units` on `subscriptions` collection and create `overage_records` documents per-charge.

Sprint breakdown (suggested)
- Sprint 0 (done / in-progress)
  - Add UsageTrackingService integration and changes to BillingService; implement Billing gateway factory and Stripe skeleton.
  - Add admin billing endpoint (internal) and minimal webhook handler.
  - Unit tests for webhook handler and immediate overage policy.
  - Quality gate: run `make test-unit` and fix failures.

- Sprint 1 (billing core hardening + scheduler)
  Goals:
    - Implement Celery task orchestration and move beat schedule into deploy config.
    - Add admin endpoint hardening (X-INTERNAL-TOKEN) and role check (already present).
    - Add unit tests for idempotency of invoice generation (assert existing invoice is skipped).
    - Add integration test for Celery billing task (worker-run integration using test broker if available).
    - Add dunning/payment attempt flow and retry behaviour when `BILLING_ENABLED=true`.
  Regression checkpoints:
    - After Celery task integration: run unit tests, integration tests for billing, and run `make test-all` if codebase changed.

- Sprint 2 (API policy + billing UX)
  Goals:
    - Implement rudimentary API policy: store API call credits, record API_CALL usage, enforce via middleware.
    - Implement overage billing choice B behavior (monthly aggregation only).
    - Implement billing UI hooks for invoices and payments.
    - Run full test-suite (unit+integration+e2e) if application code was changed.

- Sprint 3 (production readiness)
  Goals:
    - Add Stripe production wiring and webhook signing verification.
    - Harden admin endpoints, logging, Sentry traces.
    - Add migration scripts if any schema changes required (not needed now - no users exist).
    - Full regression: make test-all (and performance + e2e as required).

Testing & CI guidance
- Always run `make test-unit` after each change. Fix failing tests before moving on.
- At sprint end, run `make test-all` (integration/e2e/performance) if application code was changed.
- Add pytest markers when creating tests: `pytestmark = pytest.mark.unit|integration|e2e|performance` as appropriate.

Developer tasks to complete immediately (next steps)
1. Commit all local changes to `feature/billing-refactor` and push (you asked for this earlier). If CI cannot push from this environment, run the git commands locally:
   - git add -A
   - git commit -m "chore(billing): ..."
   - git push origin HEAD:feature/billing-refactor
2. Run unit tests: `make test-unit`. Fix failures as required. Repeat until green.
3. Add idempotency unit tests for invoice generation and Celery integration tests.
4. Move Celery beat config into deploy config and write docs for operator on how to enable beat.

Deliverable files created / to create
- plan-businessOperationsRefactorPlan.prompt.md  (this file)
- docs/DEVELOPER_BILLING_GUIDE.md  (developer guide; create next)
- business_operations_refactor_plan.md (optional final plan copy)

Notes / assumptions
- No migration required now (no users in DB).
- Branch to work from: `develop` -> `feature/billing-refactor` (you confirmed branch exists).
- `BILLING_ENABLED=true` is set in environment for dev/testing per your instruction.
