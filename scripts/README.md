```markdown
stripe_webhook_harness.py

Usage:

API_BASE=http://localhost:8000 INVOICE_NUMBER=INV-12345 python3 scripts/stripe_webhook_harness.py

This posts a permissive invoice.payment_succeeded payload to the webhook endpoint and polls the invoices endpoint until it sees the invoice reach status 'paid' (configurable via EXPECTED_STATUS env var). Intended for local/CI verification when STRIPE_WEBHOOK_SECRET is not set.

Provisioning & metrics token
---------------------------

For information on rotating and provisioning the `METRICS_AUTH_TOKEN` used by Prometheus, see
`monitoring/prometheus/secrets/PROVISIONING.md`.

Quick example: write the `METRICS_AUTH_TOKEN` environment secret into the runner filesystem before
starting Prometheus. Example GitHub Actions step:

```yaml
- name: Provision Prometheus metrics token
  run: |
    mkdir -p monitoring/prometheus/secrets
    printf "%s" "$METRICS_AUTH_TOKEN" > monitoring/prometheus/secrets/metrics_bearer_token
    chmod 600 monitoring/prometheus/secrets/metrics_bearer_token
  env:
    METRICS_AUTH_TOKEN: ${{ secrets.METRICS_AUTH_TOKEN }}

# After this step you may start Prometheus on the runner or deploy the stack that mounts the file.
```

Local rotation helper:

```bash
./scripts/rotate_metrics_token.sh
```

```
