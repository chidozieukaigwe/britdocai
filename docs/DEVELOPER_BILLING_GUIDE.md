Developer Billing Guide

Overview
--------
This guide explains how to run the billing/admin workflows locally and in test containers, how the admin/dev-trigger endpoint works, and the simple user payment flow for the Starter tier (£29.99 / month).

Admin / Dev-trigger endpoint
----------------------------
- Endpoint: POST /api/v1/business/internal/billing/generate
- Purpose: Trigger a billing run for a given billing cycle (or current month if not provided).
- Security:
  - Requires a valid authenticated user with role ADMIN or INTERNAL.
  - If the environment variable `INTERNAL_API_TOKEN` is set, the request must include the header `X-INTERNAL-TOKEN` that matches this value. This provides a lightweight defense-in-depth control for service-to-service calls and scheduled jobs.
  - Example header: `X-INTERNAL-TOKEN: <value-of-INTERNAL_API_TOKEN>`

Usage (developer)
------------------
To call the endpoint locally (when running the API via docker compose test or local uvicorn):

1. Set the env var (for tests only):

```bash
export INTERNAL_API_TOKEN=dev_secret_token
export BILLING_ENABLED=true
```

2. Call the endpoint with a valid admin user token (or create an admin user in test DB) and the header `X-INTERNAL-TOKEN`:

```bash
curl -X POST \
  -H "Authorization: Bearer <ADMIN_JWT>" \
  -H "X-INTERNAL-TOKEN: $INTERNAL_API_TOKEN" \
  http://localhost:8000/api/v1/business/internal/billing/generate
```

Celery worker & Celery beat (scheduling)
----------------------------------------
In tests we provide `docker-compose.test.yml` services `test-celery` and `test-celery-beat` that run the Celery worker and beat.

Task name (Celery): `business.generate_monthly_invoices`

The Celery task signature is:
```
generate_monthly_invoices(cycle: str = None, mongodb_uri: str = None, mongodb_db: str = None)
```
- If `mongodb_uri` and `mongodb_db` are provided, the task will create its own Motor client inside the task's event loop. This avoids cross-event-loop Motor errors seen during integration tests.
- The task is synchronous (typical for Celery). For production, schedule the task via Celery beat, e.g., run on the 1st of each month.

Developer quickstart (local docker tests)
----------------------------------------
- Run unit tests: `make test-unit` (runs tests inside Docker)
- Run full tests: `make test-all`

Billing & payment flow (starter tier example)
---------------------------------------------
1. User signs up and selects Starter tier (£29.99 / month) via `POST /api/v1/business/subscribe`.
2. A subscription record is created with `tier: starter` and `monthly_quota_documents: 500`.
3. Each successful `POST /api/v1/pipeline/process-invoice` will call `subscription_service.check_and_reserve()` which reserves quota before starting processing; if quota exceeded for free tier, the request is rejected with 402.
4. Monthly billing flow (automated):
   - Celery Beat triggers the `business.generate_monthly_invoices` task for the previous month.
   - The task creates invoices for users with pending overages or paid tiers.
   - If `BILLING_ENABLED=true`, the BillingService will attempt to charge via the `PaymentGateway` interface. In our current implementation the `PaymentGateway` is a placeholder; tests monkeypatch `PaymentGateway` to simulate success/failure.
   - On successful charge, invoice status is set to `paid` and payment attempts are recorded. On failure, invoice status is set to `due` and an attempt is recorded. Dunning and retries are planned Sprint-2 work.

Simplistic user workflow for monthly Starter charge (manual)
----------------------------------------------------------
- Developer flow (manual charge):
  1. Admin triggers the billing run (or Celery Beat runs it).
  2. Invoice is generated for the billing cycle and the system attempts to charge the user's payment method.
  3. If successful, invoice becomes `paid`; if failure, invoice becomes `due` and a dunning flow would be triggered later.

Notes and Next Steps
--------------------
- Replace `PaymentGateway` placeholder with a Stripe adapter (skeleton ready in codebase). Add webhook endpoints to handle subscription/invoice.payment events.
- Implement overage billing policy and admin reporting for usage and revenue.
- Add monitoring and alerts around Celery workers and failed billing runs.

Contact
-------
For questions or to run billing locally, ping the developer team or consult the test logs at `test-unit.log` and `test-all.log` in the repository root.

