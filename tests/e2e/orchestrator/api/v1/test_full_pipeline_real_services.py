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
from importlib import util as importlib_util
from datetime import datetime as _dt
import traceback
import os
from types import SimpleNamespace

import pytest
from fastapi import status

# Reuse project e2e helpers and invoice generator to keep consistency with other E2E tests
from tests.e2e.utils.e2e_helpers import wait_for_job_completion_async
from tests.e2e.utils.invoice_generator import generate_ocr_friendly_pdf
from app.main import app as _app
from business_operations.api.v1 import admin_billing as _admin_billing
from user_management.models.user_models import UserDB, UserRole, UserStatus
from tests.e2e.conftest import fetch_verification_link_for_email

# Quick runtime check: ensure an async test plugin is available (pytest-asyncio or anyio).
if not (importlib_util.find_spec("pytest_asyncio") or importlib_util.find_spec("anyio")):
    raise RuntimeError(
        "Async test plugin not found: install pytest-asyncio or anyio (pytest-anyio) to run E2E async tests."
    )


# small print helper so test logs are visible in CI stdout
def _p(msg, *args):
    try:
        if args:
            print(msg % args)
        else:
            print(msg)
    except Exception:
        # fallback to safe printing
        print(msg, args)


@pytest.mark.true_e2e
@pytest.mark.asyncio
async def test_full_pipeline_real_services(
    initialize_infrastructure,
    test_mongodb_client,
    real_virus_scanner,
):
    """
    Golden-path E2E test that exercises the real stack.

    This test mirrors the style and patterns used in the project's other E2E tests
    (see `tests/e2e/orchestrator/api/v1/test_pipeline_orchestrator_api_e2e.py`) so it is
    consistent with fixtures, DB access (async Motor), and poll helpers.
    """

    db = test_mongodb_client

    # Create a real test user via the public API, verify email via DB token, then login to obtain a real access token.
    import uuid
    import os
    import httpx

    # Determine whether to talk to external API or in-process app
    external_api = os.environ.get('API_URL') or os.environ.get('TEST_API_URL') or None
    use_external = os.environ.get('E2E_ONLY', 'false').lower() == 'true' or bool(external_api)
    # TRUE_E2E opt-in: require production-like external API usage
    TRUE_E2E = os.environ.get('TRUE_E2E', 'false').lower() == 'true'
    if TRUE_E2E:
        assert use_external and external_api, (
            "TRUE_E2E requires an external API (set API_URL or TEST_API_URL and run against the API container)"
        )

    # Ensure a clean DB state for pipeline-related collections
    try:
        await db.pipeline_orchestration_jobs.delete_many({})
        await db.billing_invoices.delete_many({})
        await db.usage_records.delete_many({})
        await db.subscriptions.delete_many({})
        await db.quota_limits.delete_many({})
    except Exception:
        pass

    # Create HTTP client (external vs in-process)
    if use_external and external_api:
        client = httpx.AsyncClient(base_url=external_api, timeout=60.0)
    else:
        client = httpx.AsyncClient(app=_app, base_url="http://test", timeout=60.0)

    # Register a fresh user
    test_email = f"e2e_{uuid.uuid4().hex[:8]}@example.com"
    test_password = "TestPassword123!"

    _p("Registering test user %s", test_email)
    reg_payload = {
        "email": test_email,
        "password": test_password,
        "full_name": "E2E Test User",
        "company": "Test Company Ltd",
        "role": "end_user"
    }

    try:
        reg_resp = await client.post("/api/auth/register", json=reg_payload)
    except Exception as e:
        await client.aclose()
        raise

    assert reg_resp.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED), ("Register failed", reg_resp.status_code, getattr(reg_resp, 'text', None))

    reg_body = reg_resp.json() if getattr(reg_resp, 'text', None) else {}
    user_id = reg_body.get('id') or reg_body.get('user_id')
    assert user_id, f"Register response did not include user id: {reg_body}"

    # Attempt to verify email by exercising the real verification flow.
    verify_resp = None

    # 1) Try MailHog-captured email first (if MailHog is available in the test stack)
    try:
        verification_link = await fetch_verification_link_for_email(test_email, timeout=30)
    except Exception:
        verification_link = None

    if verification_link:
        # Try GET the full link (some apps implement verification via GET redirect)
        try:
            verify_resp = await client.get(verification_link)
        except Exception:
            verify_resp = None

        # If GET wasn't successful, try extracting token and POST to verify endpoint
        if not verify_resp or verify_resp.status_code not in (status.HTTP_200_OK, status.HTTP_302_FOUND, status.HTTP_204_NO_CONTENT, status.HTTP_202_ACCEPTED):
            try:
                from urllib.parse import urlparse, parse_qs
                q = urlparse(verification_link).query
                token = parse_qs(q).get('token', [None])[0]
            except Exception:
                token = None

            if token:
                verify_resp = await client.post("/api/auth/verify-email", json={"token": token})

        # Debug: log verification response for triage
        try:
            _p("Verification attempted via link/token; verify_resp status=%s body=%s", getattr(verify_resp, 'status_code', None), getattr(verify_resp, 'text', None))
        except Exception:
            pass

    # 2) For pure E2E require MailHog-captured verification link only.
    # Do not fall back to DB token lookup here — that bypasses the email transport.
    if not verification_link:
        raise AssertionError(f"MailHog verification required for pure E2E; no verification email found for {test_email}")

    # Enforce verification success; DO NOT modify DB to mark users active in this test.
    # Accept a range of successful responses (200, 202, 204, 302) as different
    # implementations may redirect or return no-content on success.
    if not verify_resp or verify_resp.status_code not in (
        status.HTTP_200_OK,
        status.HTTP_202_ACCEPTED,
        status.HTTP_204_NO_CONTENT,
        status.HTTP_302_FOUND,
    ):
        # Diagnostics: fetch MailHog API messages for this recipient and dump DB token record if present
        try:
            mailhog_api = os.environ.get('MAILHOG_API_URL', 'http://mailhog:8025')
            async with httpx.AsyncClient(timeout=5.0) as mhc:
                mh_resp = await mhc.get(f"{mailhog_api}/api/v2/search", params={"kind": "to", "query": test_email})
                mh_text = mh_resp.text if mh_resp is not None else '<no mailhog response>'
        except Exception as _e:
            mh_text = f"<mailhog fetch error: {_e}>"

        try:
            token_doc = await db.email_verification_tokens.find_one({"user_id": user_id})
            if not token_doc:
                token_doc = await db.email_verification_tokens.find_one({"email": test_email})
        except Exception as _e:
            token_doc = f"<db lookup error: {_e}>"

        _p("MAILHOG API search result: %s", mh_text)
        _p("DB email_verification_tokens record: %s", token_doc)
        raise AssertionError("Email verification failed; test requires exercising the real verification flow")

    # Login to obtain access token
    login_resp = await client.post("/api/auth/login", json={"email": test_email, "password": test_password})
    assert login_resp.status_code == status.HTTP_200_OK, ("Login failed", login_resp.status_code, getattr(login_resp, 'text', None))
    token = login_resp.json().get('access_token') or login_resp.json().get('token')
    assert token, "Login did not return an access token"

    # Attach auth header to client
    if hasattr(client, 'headers'):
        client.headers.update({"Authorization": f"Bearer {token}"})

    # Minimal admin user object used when overriding admin dependency for in-process client
    admin_user = SimpleNamespace(
        id=str(user_id),
        email=test_email,
        role=getattr(UserRole, 'ADMIN', getattr(UserRole, 'admin', 'admin')),
        status=getattr(UserStatus, 'ACTIVE', getattr(UserStatus, 'active', 'active')),
    )

    _p("Starting full-pipeline E2E test for user_id=%s", user_id)

    # ===== 1. Seed subscription + quota limits to avoid 429/402 flakes =====
    billing_cycle = _dt.now().strftime("%Y-%m")
    # Use the real subscription API and assert expected responses; do not fallback to direct DB seeding.
    _p("Creating subscription via API for user=%s billing_cycle=%s", user_id, billing_cycle)
    resp = await client.post("/api/v1/business/subscribe", params={"tier": "starter"})
    _p("Subscribe response=%s body=%s", resp.status_code, getattr(resp, "text", None))

    # Require the subscribe endpoint to succeed; fail fast with a clear message if it doesn't.
    assert resp.status_code == status.HTTP_200_OK, (
        "Subscribe API failed",
        resp.status_code,
        getattr(resp, "text", None),
    )

    # Optionally validate expected response shape (be permissive to allow implementations that return different keys)
    try:
        resp_body = resp.json()
    except Exception:
        resp_body = None

    if resp_body:
        # Accept either explicit success flag, returned tier, or returned user_id matching our test user
        assert (
            resp_body.get("success") is True
            or resp_body.get("tier") == "starter"
            or resp_body.get("user_id") == user_id
        ), f"Unexpected subscribe response body: {resp_body}"

    # Wait briefly for the subscription service to upsert quota_limits via application code
    quota_doc = None
    deadline = time.time() + 10
    while time.time() < deadline:
        quota_doc = await db.quota_limits.find_one({"user_id": user_id, "billing_cycle": billing_cycle})
        if quota_doc:
            break
        await asyncio.sleep(0.5)

    # Fail if quota_limits were not created by the application within the timeout
    assert quota_doc is not None, (
        "quota_limits not created after subscribing; subscription flow failed to seed quota_limits",
        resp_body,
    )
    _p("Subscription seeding complete for user=%s", user_id)

    # ===== 2. Generate small test PDF and upload =====
    pdf_content = generate_ocr_friendly_pdf()
    files = {"file": ("test_invoice.pdf", pdf_content, "application/pdf")}

    _p("Uploading PDF of %d bytes for user=%s", len(pdf_content), user_id)
    upload_resp = await client.post("/api/v1/pipeline/process-invoice", files=files)
    _p("Upload response status=%s", upload_resp.status_code)
    assert upload_resp.status_code in (status.HTTP_200_OK, status.HTTP_202_ACCEPTED), (
        "Unexpected upload response",
        upload_resp.status_code,
    )

    upload_body = upload_resp.json()
    job_id = upload_body.get("job_id")
    assert job_id, "Upload response did not return a job_id"

    _p("Upload returned job_id=%s, waiting for completion...", job_id)

    # ===== 3. Wait for job completion using shared helper =====
    completed = await wait_for_job_completion_async(client, job_id, timeout_seconds=180, poll_interval=3)
    _p("Job %s completion status: %s", job_id, completed)
    assert completed, f"Job {job_id} did not complete in time"

    # Verify job document in DB
    job_doc = await db.pipeline_orchestration_jobs.find_one({"job_id": job_id})
    _p("Job document: %s", job_doc)
    assert job_doc is not None
    assert job_doc.get("status") == "complete"

    # DEBUG: dump related DB collections to aid investigation when invoice generation fails
    try:
        billing_docs = await db.billing_invoices.find({"user_id": user_id}).to_list(length=10)
        _p("DEBUG billing_invoices: %s", billing_docs)

        usage_docs = await db.usage_records.find({"user_id": user_id}).to_list(length=50)
        _p("DEBUG usage_records: %s", usage_docs)

        subs_docs = await db.subscriptions.find({"user_id": user_id}).to_list(length=5)
        _p("DEBUG subscriptions: %s", subs_docs)

        quota_docs = await db.quota_limits.find({"user_id": user_id}).to_list(length=5)
        _p("DEBUG quota_limits: %s", quota_docs)

        recent_jobs = await db.pipeline_orchestration_jobs.find({"user_id": user_id}).sort("created_at", -1).limit(5).to_list(length=5)
        _p("DEBUG recent pipeline_orchestration_jobs: %s", recent_jobs)
    except Exception as e:
        _p("DEBUG dump failed: %s", e)

    # ===== 4. Find generated invoice =====
    # Prefer triggering invoice generation via the application's API (exercise real BillingService in-app).
    try:
        _p("Triggering invoice generation via app endpoint for billing_cycle=%s", billing_cycle)
        # Attempt to call a well-known admin endpoint that should trigger invoice generation.
        # If your app exposes a different route, update this path to match the implementation.
        # admin endpoints are mounted under the business router's internal prefix:
        # POST /api/v1/business/internal/billing/generate
        endpoint_path = "/api/v1/business/internal/billing/generate"
        headers = {}
        # Ensure INTERNAL_API_TOKEN is present in the test process so admin endpoint validation succeeds.
        test_internal_token = os.getenv("INTERNAL_API_TOKEN")
        if TRUE_E2E and not test_internal_token:
            raise AssertionError("TRUE_E2E requires INTERNAL_API_TOKEN to be set in the test environment")
        # Set env for the app process only if the token exists
        if test_internal_token:
            os.environ["INTERNAL_API_TOKEN"] = test_internal_token
            headers = {"X-INTERNAL-TOKEN": test_internal_token}
        else:
            headers = {}

        # Apply override only if the client is the in-process TestClient (it exposes .app)
        gen_resp = None
        try:
            # For pure E2E require calling the external API container for admin endpoints.
            if hasattr(client, 'app'):
                raise AssertionError("Pure E2E requires running against an external API; in-process admin overrides are not allowed")

            # Remote API container: call admin endpoint using X-INTERNAL-TOKEN header only.
            endpoint_path = "/api/v1/business/internal/generate-invoices"
            gen_resp = await client.post(endpoint_path, json={"billing_cycle": billing_cycle}, headers=headers)
        finally:
            # Do not mutate process environment in tests; headers are sufficient for remote calls.
            pass
    except Exception as e:
        _p("Invoice generation endpoint call raised exception: %s", e)
        gen_resp = None

    invoice = None
    # If endpoint returned 200 we assume generation ran inside the app and we can query the DB for invoices.
    if gen_resp is not None:
        _p("Invoice generation endpoint response: %s", getattr(gen_resp, 'status_code', None))
        if gen_resp.status_code == status.HTTP_200_OK:
            _p("Invoice generation endpoint accepted the request, polling DB for invoice...")
            deadline = time.time() + 30
            while time.time() < deadline:
                invoice = await db.billing_invoices.find_one({"user_id": user_id, "billing_cycle": billing_cycle})
                if invoice:
                    break
                await asyncio.sleep(1)
        elif gen_resp.status_code in (status.HTTP_404_NOT_FOUND, status.HTTP_405_METHOD_NOT_ALLOWED):
            # Endpoint not implemented on this deploy; fall back to in-process BillingService call below.
            _p("Invoice generation endpoint not available (status=%s); falling back to in-process BillingService.", gen_resp.status_code)
            gen_resp = None
        else:
            # Endpoint exists but returned an error — fail fast to surface correct app behavior.
            _p("Invoice generation endpoint returned error status=%s body=%s", gen_resp.status_code, getattr(gen_resp, 'text', None))
            # Collect additional diagnostics from API health endpoints to help pinpoint the failure
            try:
                health = await client.get("/health")
                infra = await client.get("/infrastructure/health")
                services = await client.get("/services/health")
                diag = {
                    "health_status": getattr(health, 'status_code', None),
                    "health_body": getattr(health, 'text', None),
                    "infrastructure_status": getattr(infra, 'status_code', None),
                    "infrastructure_body": getattr(infra, 'text', None),
                    "services_status": getattr(services, 'status_code', None),
                    "services_body": getattr(services, 'text', None),
                }
            except Exception as _e:
                diag = {"health_error": str(_e)}

            # Attach captured app logs (in-process) to the diagnostic payload if available
            try:
                if hasattr(client, 'app') and hasattr(client.app.state, '_test_logs'):
                    diag['app_logs'] = client.app.state._test_logs[-50:]
                elif hasattr(_app, 'state') and hasattr(_app.state, '_test_logs'):
                    diag['app_logs'] = _app.state._test_logs[-50:]
            except Exception:
                pass

            raise AssertionError("Invoice generation endpoint failed", gen_resp.status_code, getattr(gen_resp, 'text', None), diag)

    # Require the invoice generation endpoint to be present and successful.
    if gen_resp is None:
        _p("Invoice generation endpoint did not respond (exception occurred); failing test to preserve pure E2E semantics")
        raise AssertionError("Invoice generation endpoint is not available; test requires app endpoint to generate invoices")

    # Endpoint returned a response; require success (200) to proceed with E2E flow.
    if gen_resp.status_code != status.HTTP_200_OK:
        _p("Invoice generation endpoint returned non-200 status=%s body=%s", gen_resp.status_code, getattr(gen_resp, 'text', None))
        raise AssertionError("Invoice generation endpoint failed", gen_resp.status_code, getattr(gen_resp, 'text', None))

    # Endpoint accepted the request; poll DB for invoice creation.
    _p("Invoice generation endpoint accepted the request, polling DB for invoice...")
    deadline = time.time() + 30
    invoice = None
    while time.time() < deadline:
        invoice = await db.billing_invoices.find_one({"user_id": user_id, "billing_cycle": billing_cycle})
        if invoice:
            break
        await asyncio.sleep(1)

    # ===== 5. If invoice not paid, POST a signed Stripe webhook and verify payment is processed =====
    if invoice.get("status") != "paid":
        # Require webhook secret to be configured for true end-to-end verification
        secret = os.getenv("STRIPE_WEBHOOK_SECRET")
        assert secret, "STRIPE_WEBHOOK_SECRET must be set in the test environment to exercise Stripe webhook verification"

        payload = {
            "type": "invoice.payment_succeeded",
            "data": {"object": {"metadata": {"invoice_number": invoice.get("invoice_number")}}},
        }
        payload_str = json.dumps(payload)

        # Build Stripe-style signature header: t=<timestamp>,v1=<hmac_sha256(hex)>
        import hmac
        import hashlib

        timestamp = int(time.time())
        signed_payload = f"{timestamp}.{payload_str}".encode("utf-8")
        signature = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
        sig_header = f"t={timestamp},v1={signature}"

        headers = {
            "Stripe-Signature": sig_header,
            "Content-Type": "application/json",
        }

        # If stripe SDK is available, validate the generated header locally using SDK
        try:
            import stripe
            try:
                # This will raise if signature validation fails according to Stripe's logic
                stripe.Webhook.construct_event(payload_str, sig_header, secret)
            except Exception as e:
                raise AssertionError("Local Stripe SDK verification failed", e)
        except Exception:
            # If stripe SDK is not present in the test image, fail explicitly to enforce SDK usage
            raise AssertionError("stripe SDK must be installed in test image to run signed webhook verification")

        _p("Posting signed webhook payload for invoice_number=%s", invoice.get("invoice_number"))
        webhook_resp = await client.post(
            "/api/v1/business/webhooks/stripe", content=payload_str, headers=headers
        )

        _p("Webhook response status=%s body=%s", webhook_resp.status_code, getattr(webhook_resp, 'text', None))
        assert webhook_resp.status_code == status.HTTP_200_OK, (
            "Stripe webhook endpoint did not accept signed payload",
            webhook_resp.status_code,
            getattr(webhook_resp, 'text', None),
        )

        # Poll DB for invoice paid status
        async def invoice_paid():
            inv = await db.billing_invoices.find_one({"_id": invoice.get("_id")})
            return inv and inv.get("status") == "paid"

        # wait up to 30s for webhook to take effect
        deadline = time.time() + 30
        while time.time() < deadline:
            if await invoice_paid():
                break
            await asyncio.sleep(1)

        inv_after = await db.billing_invoices.find_one({"_id": invoice.get("_id")})
        _p("Invoice after webhook processing: %s", inv_after)
        assert inv_after and inv_after.get("status") == "paid"

    # Final: invoice should be marked paid
    invoice_final = await db.billing_invoices.find_one({"user_id": user_id})
    _p("Final invoice state: %s", invoice_final)
    assert invoice_final and invoice_final.get("status") == "paid"
