Required env vars (example):

```bash
export PAYMENT_GATEWAY=stripe
export STRIPE_SECRET_KEY=sk_test_...
export STRIPE_WEBHOOK_SECRET=whsec_...
export BILLING_ENABLED=true
export INTERNAL_API_TOKEN=dev_secret_token
```

## Operational flags (middleware & rate-limiting)

- `AUTH_MIDDLEWARE_GLOBAL`: set to `true` to register global authentication middleware that populates `request.state.current_user`. Default: `false`. If unset, some middleware (like `api_quota_middleware`) will not enforce user quotas unless routes/dependencies set the user on the request.
- `RATE_LIMIT_DEFAULT_API`: default per-hour API limit for anonymous/unspecified tiers (default `100`).
- `RATE_LIMIT_WINDOW_API`: window in seconds used for API rate limits (default `3600`).
- `RATE_LIMIT_FAIL_CLOSED`: when `true`, the rate limiter will deny requests on cache errors; otherwise it fails open.
- `API_OVERAGE_POLICY`: `allow_overage` (default) or `hard_limit` to control behavior when quotas exhausted.
- `TIER_MAP` / tier mapping: load tier-to-limit mapping via env (see `business_operations.models.subscription_models.load_tier_map_from_env`), e.g. `TIER_MAP=free:100,starter:500,professional:2000`

Example minimal webhook verification (local test via stripe CLI):

```bash
# Forward events from stripe CLI to local server
stripe listen --forward-to localhost:8000/api/v1/business/webhooks/stripe

# Or simulate a signed webhook for local testing using stripe CLI
stripe trigger invoice.payment_succeeded
```

Notes and Next Steps

- `PaymentGateway` is implemented in `src/business_operations/services/payment_gateway.py` with a factory helper `get_default_gateway()`; Stripe adapter implementation lives at `src/business_operations/services/stripe_gateway.py` and is exercised by unit tests in `tests/unit/business_operations/test_payment_gateway.py`.
  Developer Billing Guide

## Overview

This guide explains how to run the billing/admin workflows locally and in test containers, how the admin/dev-trigger endpoint works, and the simple user payment flow for the Starter tier (£29.99 / month).

## Stripe configuration (gateway + webhooks)

- Gateway selection: set `PAYMENT_GATEWAY=stripe` (already set in docker-compose.test/prod). Placeholder gateway is used when unset.
- Secrets: provide `STRIPE_SECRET_KEY` for charges and `STRIPE_WEBHOOK_SECRET` to verify signatures. Test compose files ship with placeholders (`sk_test_placeholder`, `whsec_test`); replace with real keys in non-test environments.
- Webhook endpoint: register `POST https://<host>/api/v1/business/webhooks/stripe` in the Stripe dashboard.
- Recommended events to send: `invoice.payment_succeeded`, `invoice.payment_failed`, `customer.subscription.updated`.
- Signature verification: when `STRIPE_WEBHOOK_SECRET` is set, the endpoint validates the `Stripe-Signature` header and rejects invalid signatures (400). In tests, JSON parsing is used when the secret/header is absent.
- Metadata expectations: webhook handlers look for `metadata.user_id`, `metadata.invoice_number`, and `metadata.billing_cycle` to reconcile invoices and subscriptions.

## Admin / Dev-trigger endpoint

- Endpoint: POST /api/v1/business/internal/billing/generate
- Purpose: Trigger a billing run for a given billing cycle (or current month if not provided).
- Security:
  - Requires a valid authenticated user with role ADMIN or INTERNAL.
  - If the environment variable `INTERNAL_API_TOKEN` is set, the request must include the header `X-INTERNAL-TOKEN` that matches this value. This provides a lightweight defense-in-depth control for service-to-service calls and scheduled jobs.
  - Example header: `X-INTERNAL-TOKEN: <value-of-INTERNAL_API_TOKEN>`

## Usage (developer)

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

## Celery worker & Celery beat (scheduling)

In tests we provide `docker-compose.test.yml` services `test-celery` and `test-celery-beat` that run the Celery worker and beat.

Task name (Celery): `business.generate_monthly_invoices`

The Celery task signature is:

```
generate_monthly_invoices(cycle: str = None, mongodb_uri: str = None, mongodb_db: str = None)
```

- If `mongodb_uri` and `mongodb_db` are provided, the task will create its own Motor client inside the task's event loop. This avoids cross-event-loop Motor errors seen during integration tests.
- The task is synchronous (typical for Celery). For production, schedule the task via Celery beat, e.g., run on the 1st of each month.

## Developer quickstart (local docker tests)

- Run unit tests: `make test-unit` (runs tests inside Docker)
- Run full tests: `make test-all`

## Billing & payment flow (starter tier example)

1. User signs up and selects Starter tier (£29.99 / month) via `POST /api/v1/business/subscribe`.
2. A subscription record is created with `tier: starter` and `monthly_quota_documents: 500`.
3. Each successful `POST /api/v1/pipeline/process-invoice` will call `subscription_service.check_and_reserve()` which reserves quota before starting processing; if quota exceeded for free tier, the request is rejected with 402.
4. Monthly billing flow (automated):
   - Celery Beat triggers the `business.generate_monthly_invoices` task for the previous month.
   - The task creates invoices for users with pending overages or paid tiers.
   - If `BILLING_ENABLED=true`, the BillingService will attempt to charge via the `PaymentGateway` interface. In our current implementation the `PaymentGateway` is a placeholder; tests monkeypatch `PaymentGateway` to simulate success/failure.
   - On successful charge, invoice status is set to `paid` and payment attempts are recorded. On failure, invoice status is set to `due` and an attempt is recorded. Dunning and retries are planned Sprint-2 work.

## Simplistic user workflow for monthly Starter charge (manual)

- Developer flow (manual charge):
  1. Admin triggers the billing run (or Celery Beat runs it).
  2. Invoice is generated for the billing cycle and the system attempts to charge the user's payment method.
  3. If successful, invoice becomes `paid`; if failure, invoice becomes `due` and a dunning flow would be triggered later.

## Notes and Next Steps

- Replace `PaymentGateway` placeholder with a Stripe adapter (skeleton ready in codebase). Add webhook endpoints to handle subscription/invoice.payment events.
- Implement overage billing policy and admin reporting for usage and revenue.
- Add monitoring and alerts around Celery workers and failed billing runs.

## Contact

For questions or to run billing locally, ping the developer team or consult the test logs at `test-unit.log` and `test-all.log` in the repository root.

Developer guide: Billing integration & worker tests

This document explains how to run the billing-related integration tests and the internal admin endpoint added for deterministic invoice generation checks.

Worker-based integration test

File: `tests/integration/business_operations/test_worker_generate_invoices_integration.py`

This test exercises the full path: test-runner -> broker -> Celery worker -> BillingService -> MongoDB. It is skipped by default to avoid flakiness in normal CI runs.

To run locally (requires Docker Desktop or a Docker-enabled CI runner):

1. Start test environment:

```bash
cd /Users/chido/Desktop/britdocai
docker-compose -f docker-compose.test.yml up -d
```

2. Run the worker integration test (enable explicitly):

```bash
RUN_WORKER_INTEGRATION=true docker-compose -f docker-compose.test.yml run --rm test-runner \
  pytest -q tests/integration/business_operations/test_worker_generate_invoices_integration.py::test_worker_generate_monthly_invoices_end_to_end -s --tb=short --maxfail=1
```

Notes:

- If Celery or Redis isn't available, the test falls back to running `BillingService.generate_invoices_for_billing_cycle` directly inside the test process (so it still verifies invoice generation logic).
- If the test is flaky in your environment, check container logs:
  - `docker-compose -f docker-compose.test.yml logs --tail=500 test-celery`
  - `docker-compose -f docker-compose.test.yml logs --tail=500 test-api`
  - `docker-compose -f docker-compose.test.yml logs --tail=500 test-redis`
  - `docker-compose -f docker-compose.test.yml logs --tail=500 test-mongodb`

Deterministic admin endpoint for CI

A small internal admin endpoint was added to `src/business_operations/api/v1/admin_billing.py` to run invoice generation synchronously. It is protected by an `X-INTERNAL-TOKEN` header; the expected token is configured via `INTERNAL_API_TOKEN` environment variable.

Endpoint: `POST /api/v1/generate-invoices`

Headers:

- `X-INTERNAL-TOKEN: <value of INTERNAL_API_TOKEN>`

Optional query/body params:

- `cycle` (YYYY-MM). If omitted, defaults to current month.

Response:

- `{ "ok": true, "summary": {"created": <int>, "errors": [ ... ] } }`

This endpoint is useful for a deterministic, fast CI check without running a Celery worker.

Recommended CI approach:

- Keep unit test job fast (no Celery); add a separate integration job:
  - Start `docker-compose.test.yml`
  - Set `INTERNAL_API_TOKEN` in the job (secret)
  - Call the admin endpoint with `curl` or an HTTP client to run invoice generation synchronously
  - Run additional assertions if required

How this maps to sprint plan

- We keep the worker integration test (skipped by default) to preserve deep integration coverage.
- We added a deterministic admin endpoint to enable reproducible CI checks.

Troubleshooting

- If invoices are not created:
  - Verify `BILLING_ENABLED` is set to `true` only if you want payment attempts to run; otherwise the invoice is created with `status: draft`.
  - Inspect worker logs for `Task generate_monthly_invoices called` messages.
  - Inspect BillingService logs (`business.operations.billing`) for exceptions.
