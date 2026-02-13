Invoice generation — developer guide

Purpose

This document explains how to run the invoice-generation job locally (developer/admin), how the admin/dev-trigger endpoint works, and notes for production scheduling and failure handling.

Files & services

- `src/business_operations/models/usage_models.py` — Invoice model (BillingInvoice) and usage models used by `BillingService`.
- `src/business_operations/services/billing_service.py` — BillingService with generation functions.
- `src/business_operations/api/v1/admin_billing.py` — (internal) endpoint to trigger invoice generation.
- `scripts/generate_invoices.py` — CLI helper to run the invoice generator locally.

Developer usage (local)

1. Run Docker test environment (same environment used by tests):

```bash
# from repo root
make docker-up-test  # starts test services (Mongo, Redis, MinIO, API) — if available in Makefile
# or use `docker-compose -f docker-compose.test.yml up -d` if needed
```

2. Run the invoice generation script locally (this uses the application code and connects to the configured DB):

```bash
# from repo root
python3 scripts/generate_invoices.py --cycle 2026-02
```

3. The script will log actions and create invoice documents in the `billing_invoices` collection.

Admin / Dev-trigger endpoint (internal)

- Endpoint: `POST /internal/billing/generate?cycle=YYYY-MM`
- Authentication: internal-only (not public). This endpoint is designed to be callable from admin tools or CI and should be protected by internal dev-only auth (e.g., an environment-only API key) or disabled in production if external schedulers are used.
- Behavior: when called it will:
  1. Validate the cycle param (YYYY-MM) or default to current month.
  2. Invoke `BillingService.generate_invoices_for_billing_cycle(cycle)`.
  3. Return a JSON summary of invoices created and any errors.

What happens if you forget to trigger at month end?

- In development: invoices won't be created; pending_overage_amount remains on subscriptions. A manual run (CLI or endpoint) can generate invoices for past cycles.
- In production: invoices must be scheduled. The system should have a cron/worker (e.g., a scheduled job in Kubernetes CronJob, or a hosted scheduler like Cloud Scheduler, AWS EventBridge, Cloud Scheduler, or a [Celery beat job]) that calls the invoice generation at a specific time (e.g., `00:05` first day of month). If missed, invoices can be generated retroactively by the same job for the missed cycle.

Production best practices

1. Scheduled job
   - Use an external scheduler (Kubernetes CronJob, AWS EventBridge, or similar) to call an internal, authenticated endpoint or run the invoice-generation job inside a worker container.
   - Run at a quiet hour to reduce load (e.g., 00:05 UTC on the 1st of month).

2. Idempotency and retries
   - Invoice generation job MUST be idempotent for a cycle: if run multiple times it should not create duplicate invoices. Implement this by checking `billing_invoices` for an existing invoice for `(user_id, billing_cycle, status in [draft, issued, paid])` before creating.
   - Use logging and alerts if invoice generation fails or creates partial results.

3. Monitoring & reconciliation
   - Send logs/metrics about number of invoices generated, failures, and total invoiced amount.
   - Implement a reconciliation job (later sprint) to detect subscriptions with `pending_overage_amount > 0` older than X days (indicates generation failure) and retry.

4. Payments & retry
   - If `BILLING_ENABLED=true` then after invoice creation run payment attempt (if payment instrument exists). On payment failure, mark invoice `failed` and schedule retry/dunning workflow (Sprint 3).

Notes

- The internal endpoint is intended for developer/admin use only. In production, prefer scheduler-run jobs that avoid opening an endpoint to the public.
- This guide is intentionally minimal. See the code in `src/business_operations/services/billing_service.py` for implementation details.
