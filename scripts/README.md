stripe_webhook_harness.py

Usage:

API_BASE=http://localhost:8000 INVOICE_NUMBER=INV-12345 python3 scripts/stripe_webhook_harness.py

This posts a permissive invoice.payment_succeeded payload to the webhook endpoint and polls the invoices endpoint until it sees the invoice reach status 'paid' (configurable via EXPECTED_STATUS env var). Intended for local/CI verification when STRIPE_WEBHOOK_SECRET is not set.
