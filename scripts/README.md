```markdown
stripe_webhook_harness.py

Usage:

API_BASE=http://localhost:8000 INVOICE_NUMBER=INV-12345 python3 scripts/stripe_webhook_harness.py

This posts a permissive invoice.payment_succeeded payload to the webhook endpoint and polls the invoices endpoint until it sees the invoice reach status 'paid' (configurable via EXPECTED_STATUS env var). Intended for local/CI verification when STRIPE_WEBHOOK_SECRET is not set.

## Metrics ingestion

Legacy BetterStack local-collector references have been deprecated. This repository
now uses Sentry for metrics in production and CI smoke-checks. For details on
deployed dashboards and alerts, see `docs/OBSERVABILITY_METRICS.md`.

If you require a local metrics collector for experiments, document it in a separate
internal note rather than keeping BetterStack-specific helpers in the main repo.
```
