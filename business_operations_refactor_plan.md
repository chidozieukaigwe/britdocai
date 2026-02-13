Business Operations Refactor Plan

Summary
-------
This document maps the original `plan.txt` to an actionable refactor plan, shows progress against each major task, provides a feature-to-tier mapping (based on scanning `src/uk_invoice_processing` and orchestrator endpoints), and lists the sprint plan/status and next actionable work items.

Feature-to-Tier Mapping (current capabilities)
---------------------------------------------
Notes: capabilities are derived from scanning `src/uk_invoice_processing` and the orchestrator `process-invoice` flow. The primary axis used today is document volume, but features below can be used to differentiate tiers.

Tier mapping table (feature-oriented)
- free
  - Documents/month: 100
  - Features: Basic OCR extraction (pattern-based), basic VAT extraction, minimal validation, email support (manual)
  - Applicable components: UKInvoiceProcessingService -> _fast_extraction (PatternBasedExtractor)
- starter
  - Documents/month: 500
  - Features: Everything in free + improved extraction for amounts, basic address parsing, MTD transformation (limited), integration-visible usage reporting via `GET /api/v1/business/usage/my-usage`
  - Applicable components: Address parsing, MTD transformer
- professional
  - Documents/month: 2,000
  - Features: Enhanced accuracy (zone-aware + entity/BIO), batch processing support (pipeline orchestration), API access (document upload & processing endpoints), access to invoices via API, better SLAs
  - Applicable components: ZoneAwareExtractor, EntityTagExtractor, PipelineOrchestrator batching
- business
  - Documents/month: 10,000
  - Features: Custom models / custom extraction configs, priority processing (worker priority + SLA), account management, dedicated onboarding & higher support (phone/account manager), reporting and analytics
  - Applicable components: plugin points in UKInvoiceProcessingService and orchestrator; operational changes needed (queues, worker scaling)

Observations from scanning code
- The UK invoice processor supports multiple extraction strategies: pattern-based, zone-aware, BIO-entity extraction, layout analysis, address parsing, HMRC validation, MTD transformation, line item extraction, etc. These are natural feature flags for tier differentiation.
- The `process-invoice` orchestrator endpoint calls `subscription_service.check_and_reserve()` to reserve quota before starting processing. This is the integration point for usage enforcement and is already wired.
- `business_operations` package contains: usage tracking, subscription service, billing service, celery tasks, and API endpoints (usage, invoices, subscribe). This is mostly ready but required the refactor items we have implemented (billing flow, Celery task improvements, admin endpoint hardening).

Sprint breakdown and current status
----------------------------------
Planned sprints (high-level):
- Sprint 0 (setup, safety, tests)
  - Goals: Add safety checks, create integration test harness, add CI-oriented docker-compose.test services, ensure tests run in Docker, wire ApplicationBootstrap to avoid test-time DB calls.
  - Status: Done (items completed during prior work):
    - Test harness already existed; we created Celery services in docker-compose.test.yml (test-celery & test-celery-beat).
    - Added unit tests for billing behaviors and idempotency.
    - Fixed integration test for Celery billing task.
    - Hardening admin endpoint (X-INTERNAL-TOKEN) implemented.
    - Ran `make test-unit` and `make test-all` until green.

- Sprint 1 (billing MVP & payments)
  - Goals:
    1. Move Celery beat schedule into deployment config (done: added services; further config gating may be needed in k8s manifests later)
    2. Add idempotency unit tests (done)
    3. Add integration tests for Celery task and ensure cross-loop Motor issues resolved (done)
    4. Implement payment attempt flow (basic PaymentGateway + BillingService dunning attempt) (done as a rudimentary synchronous gateway + test double)
    5. Developer guide + docs for running billing jobs, admin-trigger behaviour, and payment workflow (IN PROGRESS — I'll add docs now)
  - Status: In progress. Items 1-4 done, item 5 (docs) being added now.

- Sprint 2 (payments production integration + overage billing)
  - Goals:
    - Integrate real payment processor (Stripe) using a small adapter pattern behind PaymentGateway.
    - Implement subscription lifecycle webhook handlers (Stripe webhooks -> subscription status / invoice payment events).
    - Implement overage billing strategy (Choice A/B options documented and implemented as desired).
    - Add dunning strategy and retries, notification emails, and analytics.
  - Status: Planned / next (not yet implemented in code). We have placeholders and tests prepared to graft in gateway integration.

Sprint 3 (hardening + scaling + monitoring)
  - Goals: Rate limiting per tier, API keys/credits, monitoring & billing analytics, scaling Celery workers and queue separation for tiers.
  - Status: Planned.

Mapping of completed code tasks -> plan items
--------------------------------------------
- Hardening admin billing endpoint: Implemented (X-INTERNAL-TOKEN check). -> improves security (Sprint 0/1)
- Celery task improvements: task accepts mongodb URI/db and starts its own async loop -> resolves cross-event-loop issues in integration testing (Sprint 1)
- Celery services in `docker-compose.test.yml`: added `test-celery` and `test-celery-beat` -> test infra (Sprint 0)
- BillingService: invoice creation, pending-overage invoice generation, reset pending fields -> core billing behaviour (Sprint 1)
- PaymentGateway interface and rudimentary charging attempt in BillingService -> placeholder for production gateway (Sprint 1)
- Unit and integration tests for invoice generation, idempotency, and Celery task -> test coverage (Sprint 0/1)

Risks & open issues
-------------------
- Payment gateway is a placeholder. Real gateway integration requires API keys, webhooks, idempotency keys, and reconciliation.
- Overage billing policy needs to be finalized (how to charge: immediate vs next-invoice). Currently BillingService records payment attempts synchronously and marks invoice paid/due.
- API policy: we added admin/internal token protection to admin endpoints; consider service-to-service client credentials or network policies in production.
- Rate limiting: there's middleware in place but we should map rate-limit quotas to tiers and connect usage checks to the API layer more explicitly.

Next concrete tasks (ordered)
----------------------------
1. Add developer documentation for running billing tasks, admin/dev-trigger endpoint usage, and simple payment workflow. (I'll create `docs/DEVELOPER_BILLING_GUIDE.md` now.)
2. Add a small README section in `docs/` describing the monthly billing workflow from a user's perspective (how the £29.99 starter tier billing would work). (I'll include this in the developer-docs file.)
3. Implement a Stripe adapter and unit tests (Sprint 2 work). This requires API keys and env var wiring; we'll prepare code skeleton and tests that run with a mock.
4. Implement overage billing policy (Choice A) as a configurable option (immediate vs next-invoice). Add tests and admin reporting.
5. Implement webhook handlers for payment provider to update invoice and subscription states.

Re-run tests & verification
---------------------------
We already ran `make test-unit` and `make test-all` and fixed issues until green. The repo test logs are available at `/Users/chido/Desktop/britdocai/test-unit.log` and `/Users/chido/Desktop/britdocai/test-all.log`.

Plan artifacts created in repo
-----------------------------
- `src/business_operations/tasks/celery_tasks.py` (improved)
- `src/business_operations/services/billing_service.py` (billing + payment attempts)
- `src/business_operations/services/payment_gateway.py` (placeholder)
- `src/business_operations/api/v1/admin_billing.py` (endpoint hardening)
- `tests/unit/business_operations/test_billing_service_invoice_generation.py` (unit tests)
- `tests/unit/business_operations/test_billing_idempotency.py` (unit test)
- `tests/integration/business_operations/test_celery_billing_task.py` (integration test)
- `docs/CELERY_BILLING.md` (Celery quickstart) — created earlier

Status summary (Sprint tracker)
-------------------------------
- Sprint 0: Complete
- Sprint 1: In progress (core implementation done; docs pending)
- Sprint 2: Planned (payments production integration)

I'll now create the developer guide file `docs/DEVELOPER_BILLING_GUIDE.md` describing the admin/dev-trigger endpoint, how to run Celery worker/beat, and the simple user payment workflow for the starter tier (charging £29.99 monthly). Then I'll commit both the plan file and the docs file and run `make test-unit` to confirm tests remain green.

Proceeding to create developer guide and commit files.

