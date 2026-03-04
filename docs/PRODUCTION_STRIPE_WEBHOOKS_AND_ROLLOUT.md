## Production Stripe Webhooks & Rollout — Operational Checklist

## Purpose

This document provides a concise operational checklist for safely rolling out Stripe billing and webhooks to production, handling webhook secrets, testing, monitoring, and recovery steps.

## Quick summary

- Ensure `PAYMENT_GATEWAY=stripe` and `STRIPE_SECRET_KEY` are configured for charge paths.
- Ensure `STRIPE_WEBHOOK_SECRET` is configured for production webhook verification.
- Use the existing webhook route: POST `/api/v1/business/webhooks/stripe` which will validate signatures when `STRIPE_WEBHOOK_SECRET` is set.

## Required environment variables

- `PAYMENT_GATEWAY=stripe`
- `STRIPE_SECRET_KEY` — live secret key for production charges (keep in secret store)
- `STRIPE_WEBHOOK_SECRET` — signing secret for the webhook endpoint (keep in secret store)
- `BILLING_ENABLED=true` — enables attempts to charge invoices during invoice generation
- `INTERNAL_API_TOKEN` — token for internal admin endpoints (optional but recommended)

## Pre-rollout checklist (staging)

1. Configure a staging Stripe account (separate keys from production).
2. Set `PAYMENT_GATEWAY=stripe`, `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` in staging environment.
3. Update Stripe dashboard webhook endpoint to point to staging: `https://<staging-host>/api/v1/business/webhooks/stripe` and subscribe to events: `invoice.payment_succeeded`, `invoice.payment_failed`, `customer.subscription.updated`.
4. Run integration tests that exercise webhooks using a real Stripe SDK in CI (install `stripe` package in CI image) and set `STRIPE_WEBHOOK_SECRET` in CI.
5. Use the included script `scripts/stripe_webhook_harness.py` to post signed test events and verify invoice reconciliation flows.
6. Verify that webhook events create payment attempts and update `billing_invoices` status correctly (idempotency is enforced in `webhook_service.process_stripe_event`).

## Production rollout checklist

1. Create production Stripe keys and webhook signing secret in Stripe Dashboard.
2. Store secrets in your secret manager (Vault/Secrets Manager/GitHub Actions secrets). Do NOT store plaintext in repo or unencrypted env files.
3. Set `PAYMENT_GATEWAY=stripe`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, and `BILLING_ENABLED=true` in production configuration.
4. Register the production webhook endpoint in Stripe to point to `https://<prod-host>/api/v1/business/webhooks/stripe` and subscribe to required events.
5. Deploy application code with signature verification enabled (the app already validates `Stripe-Signature` when `STRIPE_WEBHOOK_SECRET` is present).
6. Smoke test using Stripe test events (Stripe dashboard can send test events). Verify idempotency by sending duplicate events.
7. Run the `scripts/stripe_webhook_harness.py` against production staging first (do not use this against live customers without caution). Use the harness to simulate `invoice.payment_succeeded` and `invoice.payment_failed` flows.

## Webhook secret rotation procedure

1. Add new webhook secret in Stripe (rotate in the dashboard) and copy its value to your secret manager without removing the old secret yet.
2. Deploy a rolling config change that includes both the new and old secret(s) — our endpoint only supports a single secret at a time; if you need overlapping verification, perform a brief maintenance window or implement an HMAC fallback verification step. Preferably perform the switch during low-traffic periods.
3. Monitor webhook delivery failures in the logs and Stripe dashboard; once stable for 24–48 hours, remove the old secret from the secret manager.

## Idempotency & resilience (operational notes)

- The webhook processor stores payment attempts on the invoice document and checks existing `transaction_id` values to avoid duplicate side effects. Confirm your database has appropriate indices for `billing_invoices.invoice_number` and any fields used for lookups.
- Ensure MongoDB is running as a replica set in production to support transactions if you plan to use them. The code has fallbacks for environments without transactions, but a replica set improves safety for concurrent writes.
- Stripe may retry webhooks. The app returns 200 for already-processed events and 4xx for bad signatures.

## Monitoring & alerting

- Log levels: ensure `business.operations.webhook` and `business.operations.billing` logs are collected in your aggregator (Sentry/Datadog/ELK).
- Create alerts for: repeated webhook signature failures, high rate of `invoice.payment_failed`, and repeated webhook delivery failures in Stripe dashboard.
- Dashboard metrics: number of webhook events processed, payment success/failure rates, invoice status transitions.

## Testing guidance for on-call/runbooks

1. If an invoice isn't marked `paid` after Stripe reports success: check `billing_invoices` for existing payment attempts with the Stripe `id` (webhook `data.object.id` or `payment_intent`). If absent, re-run the `scripts/stripe_webhook_harness.py` for that invoice number with a signed event.
2. If you see frequent `invalid webhook signature` errors: confirm `STRIPE_WEBHOOK_SECRET` matches the secret configured in Stripe and that the app receives the raw request body (no proxy stripping/chunking). If using a proxy/load-balancer, ensure it preserves `Stripe-Signature` header and raw body.
3. If DB connectivity fails in webhook handler: inspect DB cluster health, verify network ACLs, and check app logs for Motor connection errors. Consider failing open for non-critical flows only after careful review.

## Rollout smoke-test commands (examples)

Run these in staging before production:

```bash
# 1) Send a test signed invoice.payment_succeeded via stripe CLI (recommended)
stripe trigger invoice.payment_succeeded --api-key $STRIPE_SECRET_KEY

# 2) Or use the repo harness (requires STRIPE_WEBHOOK_SECRET)
API_BASE=https://staging.example.com INVOICE_NUMBER=INV-TEST-123 STRIPE_WEBHOOK_SECRET=$STRIPE_WEBHOOK_SECRET python3 scripts/stripe_webhook_harness.py
```

## Operational rollback plan

1. If webhook signature verification causes widespread 400s, temporarily unset `STRIPE_WEBHOOK_SECRET` in the environment to let the app accept permissive JSON parsing, then investigate the root cause (only as emergency fallback).
2. If live charges must be stopped, set `BILLING_ENABLED=false` and run a controlled maintenance window; notify affected teams.

## Where to find related implementation

- Webhook route: `src/business_operations/api/v1/business_operations.py`
- Webhook processor: `src/business_operations/services/webhook_service.py`
- Stripe gateway adapter: `src/business_operations/services/stripe_gateway.py`
- Billing flows: `src/business_operations/services/billing_service.py`
- Webhook test harness: `scripts/stripe_webhook_harness.py`

## Notes

- This repo already contains extensive test fixtures and a permissive webhook path useful for CI. For production, prefer strict SDK-based verification and keep `STRIPE_WEBHOOK_SECRET` in a managed secret store.

If you want, I can also add a short CI job snippet (GitHub Actions) that installs `stripe` and sets `STRIPE_WEBHOOK_SECRET` for the signed-webhook integration tests.
