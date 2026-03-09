```markdown
stripe_webhook_harness.py

Usage:

API_BASE=http://localhost:8000 INVOICE_NUMBER=INV-12345 python3 scripts/stripe_webhook_harness.py

This posts a permissive invoice.payment_succeeded payload to the webhook endpoint and polls the invoices endpoint until it sees the invoice reach status 'paid' (configurable via EXPECTED_STATUS env var). Intended for local/CI verification when STRIPE_WEBHOOK_SECRET is not set.

Metrics ingestion (BetterStack)
------------------------------

This repository now uses a lightweight local collector (Vector) to scrape the app's
OpenMetrics/text endpoint and forward metrics to a managed backend (BetterStack).
For local verification and CI smoke-checks, set `BETTERSTACK_API_KEY` as a GitHub
Environment secret or in your local `.env`, and follow the instructions in
`monitoring/betterstack/README.md`.

Example GitHub Actions snippet to expose the API key to a job (use an environment secret):

```yaml
- name: Provide BetterStack API key
  env:
    BETTERSTACK_API_KEY: ${{ secrets.BETTERSTACK_API_KEY }}
  run: |
    echo "BETTERSTACK_API_KEY provided to job"
```

See `monitoring/betterstack/README.md` for how to run the local Vector collector and the
`scripts/betterstack_check.sh` helper for verifying ingestion.

```
