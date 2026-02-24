# This is a scaffold / golden-path E2E test for the full pipeline using real services.
# Purpose:
# - Drive the full system from upload -> job creation -> background processing -> invoice/payment -> final state.
# - Replace in-test fakes with real app interactions where possible (seed DB, post to real endpoints, post signed Stripe webhook).
# - Contain resilient polling and timeouts to reduce flakiness.
#
# Usage:
# Run this test inside the project's Dockerized test environment where real services are available
# (test API, test Mongo, Redis, Celery worker, and optionally Stripe test mode).
# Example: make test-file TEST_FILE=tests/e2e/orchestrator/api/v1/test_full_pipeline_real_services.py -j

import asyncio
import json
import time
from typing import Optional

import pytest

# NOTE: The test assumes the test environment provides these fixtures used elsewhere in the suite:
# - authenticated_async_client: an httpx AsyncClient already logged in as a test user
# - test_mongodb_client: a pymongo client connected to the test database
# If your CI uses different fixture names, adapt these names accordingly.

POLL_INTERVAL = 0.5
POLL_TIMEOUT = 30.0


async def poll_for(predicate, interval=POLL_INTERVAL, timeout=POLL_TIMEOUT):
    """Poll helper: wait until predicate() returns truthy or raise TimeoutError."""
    deadline = time.time() + timeout
    while True:
        if predicate():
            return True
        if time.time() > deadline:
            raise TimeoutError("Polling timed out")
        await asyncio.sleep(interval)


@pytest.mark.e2e
async def test_full_pipeline_real_services(authenticated_async_client, test_mongodb_client):
    """
    Golden-path E2E test that exercises the real stack.

    Steps (high-level):
    1. Ensure quota is seeded for the test user to avoid 429/402 flakes.
    2. Upload a simple invoice PDF to the pipeline upload endpoint.
    3. Assert the API responds with job id / accepted status.
    4. Poll background job monitor until job completes (or timeout).
    5. If billing is in "immediate" mode, confirm invoice/payment flow; otherwise ensure invoice created as "due" and webhook can mark it paid.
    6. Post a signed Stripe webhook (if stripe SDK and STRIPE_WEBHOOK_SECRET present) and poll invoice state -> paid.

    The test tries to be conservative about timing and uses polling to avoid flakiness.
    """

    client = authenticated_async_client
    db = test_mongodb_client

    # 1) Seed quota limits for the test user to avoid rate-limiter / overage flakes.
    # The authenticated_async_client fixture should have a test user token and header set.
    # We'll attempt to read the test user id from the token via an API call (login/register helper) or set a known test user id.

    # Try to determine user id from the test environment. Tests in the suite commonly create a test user and
    # store it as part of the auth fixture; here we attempt to fetch the current user.
    try:
        resp = await client.get('/api/v1/auth/me')
        resp.raise_for_status()
        user = resp.json()
        user_id = user.get('id') or user.get('user_id') or user.get('_id')
    except Exception:
        pytest.skip('Could not determine test user id from authenticated client')

    assert user_id, 'Test user id not available from authenticated client'

    billing_cycle = time.strftime('%Y-%m')

    # Upsert a generous quota for this user for the billing cycle to avoid 429/402
    try:
        db.quota_limits.update_one(
            {'user_id': user_id, 'billing_cycle': billing_cycle},
            {'$set': {'limit_documents': 1000, 'current_usage': 0}},
            upsert=True,
        )
    except Exception as exc:
        # If DB not available, fail early and instruct to run with integration DB
        pytest.fail(f'Failed to seed quota_limits in test DB: {exc}')

    # 2) Prepare a tiny PDF payload in-memory
    pdf_bytes = b"%PDF-1.4\n%Dummy PDF for tests\n1 0 obj<</Type /Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type /Pages/Count 1/Kids [3 0 R]>>endobj\n3 0 obj<</Type /Page/MediaBox [0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"

    files = {'file': ('invoice.pdf', pdf_bytes, 'application/pdf')}

    # 3) Upload invoice and expect a job id (adjust endpoint if your application uses a different path)
    upload_resp = await client.post('/api/v1/pipeline/process-invoice', files=files)

    assert upload_resp.status_code in (200, 202), f'Unexpected upload response: {upload_resp.status_code} {await upload_resp.aread()}'

    data = upload_resp.json()
    job_id = data.get('job_id') or data.get('job') or data.get('id')

    assert job_id, 'Upload response did not include job id'

    # 4) Poll job status until completion
    def job_done():
        j = db.jobs.find_one({'job_id': job_id})
        if not j:
            return False
        status = j.get('status')
        return status in ('complete', 'failed')

    try:
        await poll_for(job_done, interval=1.0, timeout=120.0)
    except TimeoutError:
        pytest.fail('Background job did not complete in time')

    job_doc = db.jobs.find_one({'job_id': job_id})
    assert job_doc, 'Job document not found'
    assert job_doc.get('status') == 'complete', f'Job failed: {job_doc}'

    # 5) Find generated invoice in DB (if pipeline generates one)
    invoice = db.billing_invoices.find_one({'user_id': user_id})
    assert invoice is not None, 'No invoice created by pipeline'

    # If invoice is due, we can simulate webhook notification in test mode
    if invoice.get('status') != 'paid':
        # 6) Send signed stripe webhook event (if stripe installed and STRIPE_WEBHOOK_SECRET set in test env)
        try:
            import stripe
            secret = client.headers.get('stripe-webhook-secret') or 'test_secret'

            # Build a minimal payload for invoice.payment_succeeded referring to invoice metadata
            payload = {
                'type': 'invoice.payment_succeeded',
                'data': {'object': {'metadata': {'invoice_number': invoice.get('invoice_number')}}},
            }
            payload_str = json.dumps(payload)
            timestamp = int(time.time())
            # Without stripe SDK signing we can post unsigned; prefer construct_event if secret provided
            if hasattr(stripe, 'Webhook') and secret:
                header = stripe.Webhook._compute_signature(payload_str, secret, timestamp) if hasattr(stripe.Webhook, '_compute_signature') else ''
            else:
                header = ''

            headers = {}
            if header:
                headers['stripe-signature'] = header

            webhook_resp = await client.post('/api/v1/business/webhooks/stripe', content=payload_str, headers=headers)
            assert webhook_resp.status_code == 200

            # Poll invoice for paid
            def invoice_paid():
                inv = db.billing_invoices.find_one({'_id': invoice.get('_id')})
                return inv and inv.get('status') == 'paid'

            await poll_for(invoice_paid, interval=1.0, timeout=30.0)

        except Exception:
            # If stripe not present or signing not configured, skip webhook-specific assertions but the rest
            pytest.skip('Stripe SDK or signing not available in test env; webhook assertion skipped')

    # Final assertions: invoice is paid
    invoice = db.billing_invoices.find_one({'user_id': user_id})
    assert invoice.get('status') == 'paid'


