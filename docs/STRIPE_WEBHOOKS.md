Stripe Webhooks — verification, idempotency, and test guidance

Purpose
-------
This document describes how the application verifies Stripe webhook signatures, recommended idempotency handling for events (so duplicate deliveries are safe), and how to test webhooks in local/CI using the Stripe SDK or an HMAC fallback.

Who should read this
--------------------
Developers implementing or maintaining Stripe webhook handlers, integration tests, and CI for signed webhook events.

Environment
-----------
- STRIPE_WEBHOOK_SECRET (required in CI for strict verification)
- STRIPE_API_KEY (used for gateway integration/testing where applicable)

Primary repo locations
----------------------
- Webhook route: src/business_operations/api/v1/business_operations.py
- Webhook processing logic: src/business_operations/services/webhook_service.py
- Tests (examples): tests/integration/business_operations/test_stripe_webhook_signed_integration.py

Signature verification
----------------------
Preferred (production and CI): use Stripe's official Python SDK to verify signatures.

Example (using stripe SDK):
- stripe.Webhook.construct_event(payload, sig_header, endpoint_secret)

This verifies the header format ("t=<timestamp>,v1=<signature>"). If the signature fails, respond 400.

Fallback (tests without stripe SDK):
- Construct the signed payload: "{timestamp}.{body}".
- Compute signature: HMAC-SHA256 over that string using STRIPE_WEBHOOK_SECRET.
- Header format: t=<timestamp>,v1=<hex-hmac>

Important: the fallback only approximates Stripe signing. Use it only in test environments when the SDK is not available.

Recommended route behavior
--------------------------
- Read raw request body (bytes) and the Stripe-Signature header.
- First attempt to verify with stripe.Webhook.construct_event when the SDK and STRIPE_WEBHOOK_SECRET are available.
- If stripe SDK is not installed or verification is disabled in test mode, verify with the HMAC fallback.
- On successful verification, pass the parsed event to a service layer (e.g., webhook_service.process_stripe_event) that performs business logic.
- Return 200 for successfully handled events, 4xx for verification failures, 5xx for processing errors.

Idempotency and duplicate handling
---------------------------------
Stripe can (and will) deliver the same event more than once. Implement idempotency at the processor level:
- Derive an idempotency key: prefer Stripe event id (evt_xxx) or an invoice metadata idempotency_key if present.
- Persist a record of processed event ids (for example, a small collection processed_events or store event ids on the invoice document).
- When processing an incoming event, check whether the event id has already been processed. If yes, return 200 without re-applying side effects.

In our app:
- The webhook processor uses invoice metadata to map to an invoice in `billing_invoices` (metadata.invoice_number).
- It should append a payment_attempt record to the invoice document with fields like { success, attempt_ts, gateway_id, idempotency_key, raw_event_id }.
- Before creating a new payment_attempt, check for an existing attempt with the same idempotency_key or raw_event_id.

Database considerations
-----------------------
- Because webhooks may be processed concurrently, prefer idempotent writes (update_one/$push guarded by existence checks) or transactions if your Mongo server supports them (replica set + WiredTiger).
- Ensure a unique index exists on quota or key fields used by your logic (e.g. quota_limits: { user_id, billing_cycle } unique).

Testing webhooks (local and CI)
------------------------------
Use the test patterns already in the repo (see tests/integration/business_operations/test_stripe_webhook_signed_integration.py):
1. Insert a draft invoice into the test DB (billing_invoices) with a known invoice_number and status 'draft'.
2. Build a Stripe event JSON with data.object.metadata.invoice_number set to that invoice number.
3. Sign the event body:
   - Prefer stripe.Webhook.generate_test_header(payload=body, secret=STRIPE_WEBHOOK_SECRET) when the SDK is installed.
   - Or compute HMAC-SHA256: signature = hmac.new(secret, f"{timestamp}.{body}", sha256).hexdigest(); header = f"t={timestamp},v1={signature}".
4. POST to /api/v1/business/webhooks/stripe with Content-Type: application/json and Stripe-Signature header.
5. Poll the billing_invoices collection (or the invoices API) until invoice.status == 'paid' (with a reasonable timeout) and assert payment_attempt recorded and success == True.

CI notes:
- Install stripe SDK in CI to use proper signature generation and verification.
- Set STRIPE_WEBHOOK_SECRET in CI environment variables to the test secret used in your tests.
- Alternatively, tests can generate the HMAC fallback header using the same secret; ensure the app under test honors that path in test mode.

Idempotency test cases to include
--------------------------------
- Post the same signed event twice; assert the invoice status transitions once and only one payment_attempt is recorded.
- Post invoice.payment_failed; assert invoice remains 'due' and NotificationService is invoked (mocked) with failure details.
- Post subscription.updated; assert subscription document updated and quota_limits upserted.

Troubleshooting common failures
-------------------------------
- 500 Internal Server Error in webhook handler: check logs for the exact exception (common causes: DB connection not initialized, using sync DB client within async handlers, or missing metadata.invoice_number).
- DuplicateKeyError on upsert: ensure tests either clear DB between runs or use unique invoice numbers.
- Event not found in DB: ensure metadata.invoice_number in Stripe event matches invoice inserted in test DB.

Security best practices
----------------------
- Always verify Stripe signatures in production.
- Only accept webhook requests over HTTPS.
- Rotate STRIPE_WEBHOOK_SECRET periodically and support overlapping verification windows if you plan to rotate secrets.

References
----------
- Stripe Webhooks: https://docs.stripe.com/webhooks?lang=python
- Stripe Webhook quickstart: https://docs.stripe.com/webhooks/quickstart
- Stripe Python SDK (Webhook utilities): https://github.com/stripe/stripe-python

Next steps
----------
- Ensure STRIPE_WEBHOOK_SECRET is configured in your CI environment when running signed webhook integration tests.
- If you prefer strict signature verification in CI, install the stripe SDK in the test image and use stripe.Webhook.construct_event in the app.
- If you want, I can add a short CI snippet or GitHub Actions job that sets STRIPE_WEBHOOK_SECRET and installs stripe in the test runner.

(End of document)

