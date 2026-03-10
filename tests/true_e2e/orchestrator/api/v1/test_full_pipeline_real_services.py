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
import os
import time
import traceback
from datetime import datetime as _dt
from importlib import util as importlib_util
from types import SimpleNamespace

import pytest
from fastapi import status

from app.main import app as _app
from business_operations.api.v1 import admin_billing as _admin_billing
from tests.e2e.conftest import fetch_verification_link_for_email
# Reuse project e2e helpers and invoice generator to keep consistency with other E2E tests
from tests.e2e.utils.e2e_helpers import wait_for_job_completion_async
from tests.e2e.utils.invoice_generator import generate_ocr_friendly_pdf
from user_management.models.user_models import UserDB, UserRole, UserStatus

# Quick runtime check: ensure an async test plugin is available (pytest-asyncio or anyio).
if not (
    importlib_util.find_spec("pytest_asyncio") or importlib_util.find_spec("anyio")
):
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
    Golden-path TRUE_E2E test exercising the full system end-to-end.

    Purpose / high-level steps:
    1. Register a real user via the public API (no DB shortcuts).
    2. Poll MailDev for the verification email, exercise the verification flow
       (follow the link or POST the token to the verify endpoint).
    3. Login as the verified user to obtain a real access token.
    4. Subscribe the user to a plan via the public API (seed quotas via app code).
    5. Upload a test PDF to the pipeline and wait for the background job to complete.
    6. Trigger invoice generation via the app's admin endpoint and poll the DB.
    7. Post a signed Stripe-style webhook to mark the invoice as paid.
    8. Assert final invoice and usage records are present and correct in the DB.

    Notes:
    - This test intentionally avoids direct DB writes that would bypass the email
      transport or admin endpoints; it is intended to validate the real integration
      points of the running application.
    - For local convenience, the test supports both in-process app client and
      external API container runs; enable TRUE_E2E to force the external-path checks.
    """

    db = test_mongodb_client

    # Create a real test user via the public API, verify email via DB token, then login to obtain a real access token.
    import os
    import uuid

    import httpx

    # Determine whether to talk to external API or in-process app
    external_api = os.environ.get("API_URL") or os.environ.get("TEST_API_URL") or None
    use_external = os.environ.get("E2E_ONLY", "false").lower() == "true" or bool(
        external_api
    )
    # TRUE_E2E opt-in: require production-like external API usage
    TRUE_E2E = os.environ.get("TRUE_E2E", "false").lower() == "true"
    if TRUE_E2E:
        assert (
            use_external and external_api
        ), "TRUE_E2E requires an external API (set API_URL or TEST_API_URL and run against the API container)"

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

    # Step 1: Register a fresh test user via the public API.
    # We intentionally call the public registration endpoint to exercise validation
    # and token creation logic in the app rather than seeding DB documents.
    _p("Registering test user %s", test_email)
    reg_payload = {
        "email": test_email,
        "password": test_password,
        "full_name": "E2E Test User",
        "company": "Test Company Ltd",
        "role": "end_user",
    }

    try:
        reg_resp = await client.post("/api/auth/register", json=reg_payload)
    except Exception as e:
        await client.aclose()
        raise

    assert reg_resp.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED), (
        "Register failed",
        reg_resp.status_code,
        getattr(reg_resp, "text", None),
    )

    reg_body = reg_resp.json() if getattr(reg_resp, "text", None) else {}
    user_id = reg_body.get("id") or reg_body.get("user_id")
    assert user_id, f"Register response did not include user id: {reg_body}"

    # Step 2: Attempt to verify email by exercising the real verification flow.
    # Prefer MailDev as the canonical verification source and do not fall back
    # to direct DB manipulation when running TRUE_E2E.
    verify_resp = None

    # 1) Try MailDev-captured email first (MailDev is the canonical test capture service)
    try:
        verification_link = await fetch_verification_link_for_email(
            test_email, timeout=120
        )
    except Exception:
        verification_link = None

    if verification_link:
        # Try GET the full link (some apps implement verification via GET redirect)
        try:
            verify_resp = await client.get(verification_link)
        except Exception:
            verify_resp = None

        # If GET wasn't successful, try extracting token and POST to verify endpoint
        if not verify_resp or verify_resp.status_code not in (
            status.HTTP_200_OK,
            status.HTTP_302_FOUND,
            status.HTTP_204_NO_CONTENT,
            status.HTTP_202_ACCEPTED,
        ):
            try:
                from urllib.parse import parse_qs, urlparse

                q = urlparse(verification_link).query
                token = parse_qs(q).get("token", [None])[0]
            except Exception:
                token = None

            if token:
                verify_resp = await client.post(
                    "/api/auth/verify-email", json={"token": token}
                )

        # Debug: log verification response for triage
        try:
            _p(
                "Verification attempted via link/token; verify_resp status=%s body=%s",
                getattr(verify_resp, "status_code", None),
                getattr(verify_resp, "text", None),
            )
        except Exception:
            pass

    # 2) For pure E2E require MailDev-captured verification link only.
    # Do not fall back to DB token lookup here — that would weaken the TRUE_E2E guarantee.
    if not verification_link:
        raise AssertionError(
            f"MailDev verification required for pure E2E; no verification email found for {test_email}"
        )

    # Enforce verification success; DO NOT modify DB to mark users active in this test.
    # Accept a range of successful responses (200, 202, 204, 302) as different
    # implementations may redirect or return no-content on success.
    if not verify_resp or verify_resp.status_code not in (
        status.HTTP_200_OK,
        status.HTTP_202_ACCEPTED,
        status.HTTP_204_NO_CONTENT,
        status.HTTP_302_FOUND,
    ):
        # Diagnostics: fetch MailDev API messages for this recipient and dump DB token record if present
        try:
            maildev_api = os.environ.get("MAILDEV_API_URL", "http://maildev:1080")
            async with httpx.AsyncClient(timeout=5.0) as mhc:
                md_resp = await mhc.get(f"{maildev_api}/email")
                md_text = (
                    md_resp.text if md_resp is not None else "<no maildev response>"
                )
        except Exception as _e:
            md_text = f"<maildev fetch error: {_e}>"

        try:
            token_doc = await db.email_verification_tokens.find_one(
                {"user_id": user_id}
            )
            if not token_doc:
                token_doc = await db.email_verification_tokens.find_one(
                    {"email": test_email}
                )
        except Exception as _e:
            token_doc = f"<db lookup error: {_e}>"

        _p("MAILDEV API search result: %s", md_text)
        _p("DB email_verification_tokens record: %s", token_doc)
        raise AssertionError(
            "Email verification failed; test requires exercising the real verification flow"
        )

    # Step 3: Login to obtain an access token for authenticated API calls.
    login_resp = await client.post(
        "/api/auth/login", json={"email": test_email, "password": test_password}
    )
    assert login_resp.status_code == status.HTTP_200_OK, (
        "Login failed",
        login_resp.status_code,
        getattr(login_resp, "text", None),
    )
    token = login_resp.json().get("access_token") or login_resp.json().get("token")
    assert token, "Login did not return an access token"

    # Attach auth header to client
    if hasattr(client, "headers"):
        client.headers.update({"Authorization": f"Bearer {token}"})

    # Minimal admin user object used when overriding admin dependency for in-process client
    admin_user = SimpleNamespace(
        id=str(user_id),
        email=test_email,
        role=getattr(UserRole, "ADMIN", getattr(UserRole, "admin", "admin")),
        status=getattr(UserStatus, "ACTIVE", getattr(UserStatus, "active", "active")),
    )

    _p("Starting full-pipeline E2E test for user_id=%s", user_id)

    # Step 4: Ensure the user has a valid subscription and quota_limits.
    # We exercise the public subscription API to seed quotas via application logic
    # instead of directly inserting documents into MongoDB.
    # This validates the subscription flow as well as quota seeding.
    # ===== 1. Seed subscription + quota limits to avoid 429/402 flakes =====
    billing_cycle = _dt.now().strftime("%Y-%m")
    # Use the real subscription API and assert expected responses; do not fallback to direct DB seeding.
    _p(
        "Creating subscription via API for user=%s billing_cycle=%s",
        user_id,
        billing_cycle,
    )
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
        quota_doc = await db.quota_limits.find_one(
            {"user_id": user_id, "billing_cycle": billing_cycle}
        )
        if quota_doc:
            break
        await asyncio.sleep(0.5)

    # Fail if quota_limits were not created by the application within the timeout
    assert quota_doc is not None, (
        "quota_limits not created after subscribing; subscription flow failed to seed quota_limits",
        resp_body,
    )
    _p("Subscription seeding complete for user=%s", user_id)

    # Step 5: Generate a small, OCR-friendly PDF and upload it to the pipeline.
    # This triggers job creation and background processing by Celery/workers.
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

    # Step 6: Wait for background job completion using the shared helper.
    # The helper polls the job status endpoint until the pipeline marks it complete.
    # ===== 3. Wait for job completion using shared helper =====
    completed = await wait_for_job_completion_async(
        client, job_id, timeout_seconds=180, poll_interval=3
    )
    _p("Job %s completion status: %s", job_id, completed)
    assert completed, f"Job {job_id} did not complete in time"

    # Verify job document in DB
    job_doc = await db.pipeline_orchestration_jobs.find_one({"job_id": job_id})
    _p("Job document: %s", job_doc)
    assert job_doc is not None
    assert job_doc.get("status") == "complete"

    # DEBUG: dump related DB collections to aid investigation when invoice generation fails
    try:
        billing_docs = await db.billing_invoices.find({"user_id": user_id}).to_list(
            length=10
        )
        _p("DEBUG billing_invoices: %s", billing_docs)

        usage_docs = await db.usage_records.find({"user_id": user_id}).to_list(
            length=50
        )
        _p("DEBUG usage_records: %s", usage_docs)

        subs_docs = await db.subscriptions.find({"user_id": user_id}).to_list(length=5)
        _p("DEBUG subscriptions: %s", subs_docs)

        quota_docs = await db.quota_limits.find({"user_id": user_id}).to_list(length=5)
        _p("DEBUG quota_limits: %s", quota_docs)

        recent_jobs = (
            await db.pipeline_orchestration_jobs.find({"user_id": user_id})
            .sort("created_at", -1)
            .limit(5)
            .to_list(length=5)
        )
        _p("DEBUG recent pipeline_orchestration_jobs: %s", recent_jobs)
    except Exception as e:
        _p("DEBUG dump failed: %s", e)

    # Step 7: Trigger invoice generation via the application's admin endpoint.
    # We require an external admin endpoint and an `INTERNAL_API_TOKEN` when running
    # in TRUE_E2E mode to avoid in-process overrides.
    # ===== 4. Find generated invoice =====
    # Prefer triggering invoice generation via the application's API (exercise real BillingService in-app).
    try:
        _p(
            "Triggering invoice generation via app endpoint for billing_cycle=%s",
            billing_cycle,
        )
        # Attempt to call a well-known admin endpoint that should trigger invoice generation.
        # If your app exposes a different route, update this path to match the implementation.
        # admin endpoints are mounted under the business router's internal prefix:
        # POST /api/v1/business/internal/billing/generate
        endpoint_path = "/api/v1/business/internal/billing/generate"
        headers = {}
        # Ensure INTERNAL_API_TOKEN is present in the test process so admin endpoint validation succeeds.
        test_internal_token = __import__(
            "ocr_engine.utils.secrets", fromlist=["read_secret"]
        ).read_secret("internal_api_token") or __import__("os").getenv(
            "INTERNAL_API_TOKEN"
        )
        if TRUE_E2E and not test_internal_token:
            raise AssertionError(
                "TRUE_E2E requires INTERNAL_API_TOKEN to be set in the test environment"
            )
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
            if hasattr(client, "app"):
                raise AssertionError(
                    "Pure E2E requires running against an external API; in-process admin overrides are not allowed"
                )

            # Remote API container: call admin endpoint using X-INTERNAL-TOKEN header only.
            endpoint_path = "/api/v1/business/internal/generate-invoices"
            gen_resp = await client.post(
                endpoint_path, json={"billing_cycle": billing_cycle}, headers=headers
            )
        finally:
            # Do not mutate process environment in tests; headers are sufficient for remote calls.
            pass
    except Exception as e:
        _p("Invoice generation endpoint call raised exception: %s", e)
        gen_resp = None

    invoice = None
    # If endpoint returned 200 we assume generation ran inside the app and we can query the DB for invoices.
    if gen_resp is not None:
        _p(
            "Invoice generation endpoint response: %s",
            getattr(gen_resp, "status_code", None),
        )
        if gen_resp.status_code == status.HTTP_200_OK:
            _p(
                "Invoice generation endpoint accepted the request, polling DB for invoice..."
            )
            deadline = time.time() + 30
            while time.time() < deadline:
                invoice = await db.billing_invoices.find_one(
                    {"user_id": user_id, "billing_cycle": billing_cycle}
                )
                if invoice:
                    break
                await asyncio.sleep(1)
        elif gen_resp.status_code in (
            status.HTTP_404_NOT_FOUND,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        ):
            # Endpoint not implemented on this deploy; fall back to in-process BillingService call below.
            _p(
                "Invoice generation endpoint not available (status=%s); falling back to in-process BillingService.",
                gen_resp.status_code,
            )
            gen_resp = None
        else:
            # Endpoint exists but returned an error — fail fast to surface correct app behavior.
            _p(
                "Invoice generation endpoint returned error status=%s body=%s",
                gen_resp.status_code,
                getattr(gen_resp, "text", None),
            )
            # Collect additional diagnostics from API health endpoints to help pinpoint the failure
            try:
                health = await client.get("/health")
                infra = await client.get("/infrastructure/health")
                services = await client.get("/services/health")
                diag = {
                    "health_status": getattr(health, "status_code", None),
                    "health_body": getattr(health, "text", None),
                    "infrastructure_status": getattr(infra, "status_code", None),
                    "infrastructure_body": getattr(infra, "text", None),
                    "services_status": getattr(services, "status_code", None),
                    "services_body": getattr(services, "text", None),
                }
            except Exception as _e:
                diag = {"health_error": str(_e)}

            # Attach captured app logs (in-process) to the diagnostic payload if available
            try:
                if hasattr(client, "app") and hasattr(client.app.state, "_test_logs"):
                    diag["app_logs"] = client.app.state._test_logs[-50:]
                elif hasattr(_app, "state") and hasattr(_app.state, "_test_logs"):
                    diag["app_logs"] = _app.state._test_logs[-50:]
            except Exception:
                pass

            raise AssertionError(
                "Invoice generation endpoint failed",
                gen_resp.status_code,
                getattr(gen_resp, "text", None),
                diag,
            )

    # Require the invoice generation endpoint to be present and successful.
    if gen_resp is None:
        _p(
            "Invoice generation endpoint did not respond (exception occurred); failing test to preserve pure E2E semantics"
        )
        raise AssertionError(
            "Invoice generation endpoint is not available; test requires app endpoint to generate invoices"
        )

    # Endpoint returned a response; require success (200) to proceed with E2E flow.
    if gen_resp.status_code != status.HTTP_200_OK:
        _p(
            "Invoice generation endpoint returned non-200 status=%s body=%s",
            gen_resp.status_code,
            getattr(gen_resp, "text", None),
        )
        raise AssertionError(
            "Invoice generation endpoint failed",
            gen_resp.status_code,
            getattr(gen_resp, "text", None),
        )

    # Endpoint accepted the request; poll DB for invoice creation.
    _p("Invoice generation endpoint accepted the request, polling DB for invoice...")
    deadline = time.time() + 30
    invoice = None
    while time.time() < deadline:
        invoice = await db.billing_invoices.find_one(
            {"user_id": user_id, "billing_cycle": billing_cycle}
        )
        if invoice:
            break
        await asyncio.sleep(1)

    # ===== 5. If invoice not paid, POST a signed Stripe webhook and verify payment is processed =====
    if invoice.get("status") != "paid":
        # Require webhook secret to be configured for true end-to-end verification
        _wh = (
            __import__(
                "ocr_engine.utils.secrets", fromlist=["read_secret"]
            ).read_secret("stripe_webhook_secrets", as_json=True)
            or __import__(
                "ocr_engine.utils.secrets", fromlist=["read_secret"]
            ).read_secret("STRIPE_WEBHOOK_SECRET")
            or __import__("os").getenv("STRIPE_WEBHOOK_SECRET")
        )
        if isinstance(_wh, list) and _wh:
            secret = _wh[0]
        else:
            secret = _wh
        assert (
            secret
        ), "STRIPE_WEBHOOK_SECRET must be set in the test environment to exercise Stripe webhook verification"

        payload = {
            "type": "invoice.payment_succeeded",
            "data": {
                "object": {
                    "metadata": {"invoice_number": invoice.get("invoice_number")}
                }
            },
        }
        payload_str = json.dumps(payload)

        # Build Stripe-style signature header: t=<timestamp>,v1=<hmac_sha256(hex)>
        import hashlib
        import hmac

        timestamp = int(time.time())
        signed_payload = f"{timestamp}.{payload_str}".encode("utf-8")
        signature = hmac.new(
            secret.encode("utf-8"), signed_payload, hashlib.sha256
        ).hexdigest()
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
            raise AssertionError(
                "stripe SDK must be installed in test image to run signed webhook verification"
            )

        _p(
            "Posting signed webhook payload for invoice_number=%s",
            invoice.get("invoice_number"),
        )
        webhook_resp = await client.post(
            "/api/v1/business/webhooks/stripe", content=payload_str, headers=headers
        )

        _p(
            "Webhook response status=%s body=%s",
            webhook_resp.status_code,
            getattr(webhook_resp, "text", None),
        )
        assert webhook_resp.status_code == status.HTTP_200_OK, (
            "Stripe webhook endpoint did not accept signed payload",
            webhook_resp.status_code,
            getattr(webhook_resp, "text", None),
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


@pytest.mark.true_e2e
@pytest.mark.asyncio
async def test_complete_invoice_processing_flow(
    initialize_infrastructure,
    test_mongodb_client,
    real_virus_scanner,
):
    """
    Golden-path TRUE_E2E: complete invoice processing flow.

    Purpose / high-level steps:
    1. Register a new user via the public API (no DB shortcuts).
    2. Poll MailDev for the verification email and exercise the verification flow
       (follow the link or POST the token to the verify endpoint).
    3. Login as the verified user to obtain a real access token.
    4. Subscribe the user via the public API to seed quota limits.
    5. Upload a small OCR-friendly PDF to trigger job creation and background processing.
    6. Poll for job completion and validate the processing result.
    7. Trigger invoice generation via the admin endpoint and poll the DB for an invoice.
    8. Post a signed Stripe-style webhook to mark the invoice as paid and assert final state.

    Notes:
    - This test intentionally avoids direct DB writes that would bypass the email transport
    or admin endpoints to preserve TRUE_E2E semantics. Use `MAILDEV_API_URL`,
      `INTERNAL_API_TOKEN`, and `STRIPE_WEBHOOK_SECRET` in the test environment.
    """

    db = test_mongodb_client

    import uuid

    import httpx

    external_api = os.environ.get("API_URL") or os.environ.get("TEST_API_URL") or None
    use_external = os.environ.get("E2E_ONLY", "false").lower() == "true" or bool(
        external_api
    )
    TRUE_E2E = os.environ.get("TRUE_E2E", "false").lower() == "true"
    if TRUE_E2E:
        assert (
            use_external and external_api
        ), "TRUE_E2E requires an external API (set API_URL or TEST_API_URL and run against the API container)"

    # Clean pipeline-related collections for deterministic run
    try:
        await db.pipeline_orchestration_jobs.delete_many({})
        await db.billing_invoices.delete_many({})
        await db.usage_records.delete_many({})
        await db.subscriptions.delete_many({})
        await db.quota_limits.delete_many({})
    except Exception:
        pass

    # create client (external vs in-process)
    if use_external and external_api:
        client = httpx.AsyncClient(base_url=external_api, timeout=60.0)
    else:
        client = httpx.AsyncClient(app=_app, base_url="http://test", timeout=60.0)

    # Register user via public API
    test_email = f"e2e_{uuid.uuid4().hex[:8]}@example.com"
    test_password = "TestPassword123!"

    _p("Registering test user %s", test_email)
    reg_payload = {
        "email": test_email,
        "password": test_password,
        "full_name": "E2E Test User",
        "company": "Test Company Ltd",
        "role": "end_user",
    }

    reg_resp = await client.post("/api/auth/register", json=reg_payload)
    assert reg_resp.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED), (
        "Register failed",
        reg_resp.status_code,
        getattr(reg_resp, "text", None),
    )
    reg_body = reg_resp.json() if getattr(reg_resp, "text", None) else {}
    user_id = reg_body.get("id") or reg_body.get("user_id")
    assert user_id, f"Register response did not include user id: {reg_body}"

    # Step 2: Verify email via MailDev (canonical verification source for TRUE_E2E)
    try:
        verification_link = await fetch_verification_link_for_email(
            test_email, timeout=120
        )
    except Exception:
        verification_link = None

    if not verification_link:
        raise AssertionError(
            f"MailDev verification required for pure E2E; no verification email found for {test_email}"
        )

    try:
        verify_resp = await client.get(verification_link)
    except Exception:
        verify_resp = None

    # If GET did not complete verification, extract token and POST to the verify endpoint
    if not verify_resp or verify_resp.status_code not in (
        status.HTTP_200_OK,
        status.HTTP_302_FOUND,
        status.HTTP_204_NO_CONTENT,
        status.HTTP_202_ACCEPTED,
    ):
        from urllib.parse import parse_qs, urlparse

        try:
            q = urlparse(verification_link).query
            token = parse_qs(q).get("token", [None])[0]
        except Exception:
            token = None
        if token:
            verify_resp = await client.post(
                "/api/auth/verify-email", json={"token": token}
            )

    if not verify_resp or verify_resp.status_code not in (
        status.HTTP_200_OK,
        status.HTTP_202_ACCEPTED,
        status.HTTP_204_NO_CONTENT,
        status.HTTP_302_FOUND,
    ):
        raise AssertionError(
            "Email verification failed; test requires exercising the real verification flow"
        )

    # Login and get token
    login_resp = await client.post(
        "/api/auth/login", json={"email": test_email, "password": test_password}
    )
    assert login_resp.status_code == status.HTTP_200_OK, (
        "Login failed",
        login_resp.status_code,
        getattr(login_resp, "text", None),
    )
    token = login_resp.json().get("access_token") or login_resp.json().get("token")
    assert token, "Login did not return an access token"
    if hasattr(client, "headers"):
        client.headers.update({"Authorization": f"Bearer {token}"})

    _p("Starting full-pipeline E2E test for user_id=%s", user_id)

    # Step 4: Subscribe user via public API to seed quotas (exercise subscription flow)
    billing_cycle = _dt.now().strftime("%Y-%m")
    _p(
        "Creating subscription via API for user=%s billing_cycle=%s",
        user_id,
        billing_cycle,
    )
    resp = await client.post("/api/v1/business/subscribe", params={"tier": "starter"})
    _p("Subscribe response=%s body=%s", resp.status_code, getattr(resp, "text", None))
    assert resp.status_code == status.HTTP_200_OK, (
        "Subscribe API failed",
        resp.status_code,
        getattr(resp, "text", None),
    )

    # Wait for quota_limits to be seeded by app
    quota_doc = None
    deadline = time.time() + 10
    while time.time() < deadline:
        quota_doc = await db.quota_limits.find_one(
            {"user_id": user_id, "billing_cycle": billing_cycle}
        )
        if quota_doc:
            break
        await asyncio.sleep(0.5)
    assert quota_doc is not None, (
        "quota_limits not created after subscribing; subscription flow failed to seed quota_limits",
    )

    # Step 5: Upload PDF to trigger background processing
    pdf_content = generate_ocr_friendly_pdf()
    files = {"file": ("test_invoice.pdf", pdf_content, "application/pdf")}
    _p("Uploading PDF of %d bytes for user=%s", len(pdf_content), user_id)
    upload_resp = await client.post("/api/v1/pipeline/process-invoice", files=files)
    assert upload_resp.status_code in (status.HTTP_200_OK, status.HTTP_202_ACCEPTED), (
        "Unexpected upload response",
        upload_resp.status_code,
    )
    upload_body = upload_resp.json()
    job_id = upload_body.get("job_id")
    assert job_id, "Upload response did not return a job_id"

    # Step 6: Wait for background job completion
    completed = await wait_for_job_completion_async(
        client, job_id, timeout_seconds=180, poll_interval=3
    )
    assert completed, f"Job {job_id} did not complete in time"

    job_doc = await db.pipeline_orchestration_jobs.find_one({"job_id": job_id})
    assert job_doc is not None
    assert job_doc.get("status") == "complete"

    # Step 7: Retrieve final result and validate returned structure
    _p("5. Retrieving final result...")

    max_attempts = 3
    result_data = None

    for attempt in range(max_attempts):
        result_response = await client.get(f"/api/v1/pipeline/jobs/{job_id}/result")

        if result_response.status_code == status.HTTP_200_OK:
            result_data = result_response.json()
            _p("   Got result on attempt %s", attempt + 1)
            break
        elif result_response.status_code == 202:
            _p("   Result not ready yet (attempt %s), waiting...", attempt + 1)
            await asyncio.sleep(2)
        else:
            _p("   Unexpected status: %s", result_response.status_code)
            break

    assert result_data is not None, f"Could not get result for job {job_id}"
    assert (
        result_data.get("status") == "complete"
    ), f"Job failed: {result_data.get('error')}"

    # Step 8: Validate result structure and database state
    _p("6. Validating result structure...")

    # Basic structure validation
    assert "result" in result_data
    assert "metadata" in result_data["result"]
    assert "invoice" in result_data["result"]
    assert "validation" in result_data["result"]
    assert "business_intelligence" in result_data["result"]
    assert "processing_insights" in result_data["result"]
    assert "transformed" in result_data["result"]

    extracted_data = result_data["result"]

    # Check extraction (accept any result for MVP)
    if extracted_data:
        _p("   ✓ Data extracted: %s fields", len(extracted_data))
        # Log first few fields for debugging
        for key, value in list(extracted_data.items())[:5]:
            _p("     %s: %s", key, value)
    else:
        _p("   ⚠ No data extracted (OCR may have failed)")

    # ===== 7. VERIFY DATABASE STATE =====
    _p("7. Verifying database state...")

    job_doc = await test_mongodb_client.pipeline_orchestration_jobs.find_one(
        {"job_id": job_id}
    )

    assert job_doc is not None
    assert job_doc["status"] == "complete"
    assert job_doc["user_id"] == user_id
    assert "result" in job_doc

    _p("✓ E2E pipeline test completed successfully")

    # Step 9: Trigger invoice generation via admin endpoint (remote)
    endpoint_path = "/api/v1/business/internal/generate-invoices"
    test_internal_token = os.getenv("INTERNAL_API_TOKEN")
    if TRUE_E2E and not test_internal_token:
        raise AssertionError(
            "TRUE_E2E requires INTERNAL_API_TOKEN to be set in the test environment"
        )
    headers = {"X-INTERNAL-TOKEN": test_internal_token} if test_internal_token else {}

    if hasattr(client, "app"):
        raise AssertionError(
            "Pure E2E requires running against an external API; in-process admin overrides are not allowed"
        )

    gen_resp = await client.post(
        endpoint_path, json={"billing_cycle": billing_cycle}, headers=headers
    )
    if gen_resp.status_code != status.HTTP_200_OK:
        raise AssertionError(
            "Invoice generation endpoint failed",
            gen_resp.status_code,
            getattr(gen_resp, "text", None),
        )

    # Poll DB for invoice creation
    invoice = None
    deadline = time.time() + 30
    while time.time() < deadline:
        invoice = await db.billing_invoices.find_one(
            {"user_id": user_id, "billing_cycle": billing_cycle}
        )
        if invoice:
            break
        await asyncio.sleep(1)
    assert invoice, "Invoice not found after generation"

    # If not paid, post signed Stripe webhook
    if invoice.get("status") != "paid":
        secret = os.getenv("STRIPE_WEBHOOK_SECRET")
        assert (
            secret
        ), "STRIPE_WEBHOOK_SECRET must be set in the test environment to exercise Stripe webhook verification"
        payload = {
            "type": "invoice.payment_succeeded",
            "data": {
                "object": {
                    "metadata": {"invoice_number": invoice.get("invoice_number")}
                }
            },
        }
        payload_str = json.dumps(payload)
        import hashlib
        import hmac

        timestamp = int(time.time())
        signed_payload = f"{timestamp}.{payload_str}".encode("utf-8")
        signature = hmac.new(
            secret.encode("utf-8"), signed_payload, hashlib.sha256
        ).hexdigest()
        sig_header = f"t={timestamp},v1={signature}"
        headers = {"Stripe-Signature": sig_header, "Content-Type": "application/json"}
        # validate with stripe SDK if present
        try:
            import stripe

            stripe.Webhook.construct_event(payload_str, sig_header, secret)
        except Exception:
            raise AssertionError(
                "stripe SDK must be installed in test image to run signed webhook verification"
            )

        webhook_resp = await client.post(
            "/api/v1/business/webhooks/stripe", content=payload_str, headers=headers
        )
        assert webhook_resp.status_code == status.HTTP_200_OK, (
            "Stripe webhook endpoint did not accept signed payload",
            webhook_resp.status_code,
            getattr(webhook_resp, "text", None),
        )

        # wait for invoice to be marked paid
        deadline = time.time() + 30
        while time.time() < deadline:
            inv_after = await db.billing_invoices.find_one({"_id": invoice.get("_id")})
            if inv_after and inv_after.get("status") == "paid":
                break
            await asyncio.sleep(1)

    invoice_final = await db.billing_invoices.find_one({"user_id": user_id})
    _p("Final invoice state: %s", invoice_final)
    assert invoice_final and invoice_final.get("status") == "paid"


@pytest.mark.true_e2e
@pytest.mark.asyncio
async def test_consolidated_response_structure_validation(
    initialize_infrastructure,
    test_mongodb_client,
    real_virus_scanner,
):
    """
    TRUE_E2E consolidated-format validation.

    Purpose / high-level steps:
    1. Register a new user via the public API (no DB shortcuts).
    2. Poll MailDev for the verification email and exercise the verification flow.
    3. Login and obtain a real access token.
    4. Subscribe to seed quota limits via the public API.
    5. Upload a comprehensive UK invoice PDF requesting the consolidated format.
    6. Wait for pipeline processing and request the consolidated result.
    7. Assert the consolidated response contains all expected sections and UK-specific fields.

    Notes:
    - This test uses MailDev as the canonical verification source and requires
      the app's admin/invoice endpoints to be exercised via real API calls.
    """

    db = test_mongodb_client
    import uuid

    import httpx

    external_api = os.environ.get("API_URL") or os.environ.get("TEST_API_URL") or None
    use_external = os.environ.get("E2E_ONLY", "false").lower() == "true" or bool(
        external_api
    )
    TRUE_E2E = os.environ.get("TRUE_E2E", "false").lower() == "true"
    if TRUE_E2E:
        assert (
            use_external and external_api
        ), "TRUE_E2E requires an external API (set API_URL or TEST_API_URL and run against the API container)"

    # Register a fresh user via the public API
    if use_external and external_api:
        client = httpx.AsyncClient(base_url=external_api, timeout=60.0)
    else:
        client = httpx.AsyncClient(app=_app, base_url="http://test", timeout=60.0)

    test_email = f"e2e_{uuid.uuid4().hex[:8]}@example.com"
    test_password = "TestPassword123!"

    _p("Registering test user %s", test_email)
    reg_payload = {
        "email": test_email,
        "password": test_password,
        "full_name": "E2E Test User",
        "company": "Test Company Ltd",
        "role": "end_user",
    }

    reg_resp = await client.post("/api/auth/register", json=reg_payload)
    assert reg_resp.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED), (
        "Register failed",
        reg_resp.status_code,
        getattr(reg_resp, "text", None),
    )
    reg_body = reg_resp.json() if getattr(reg_resp, "text", None) else {}
    user_id = reg_body.get("id") or reg_body.get("user_id")
    assert user_id, f"Register response did not include user id: {reg_body}"

    # Step 2: Verify email via MailDev (canonical verification source for TRUE_E2E)
    try:
        verification_link = await fetch_verification_link_for_email(
            test_email, timeout=120
        )
    except Exception:
        verification_link = None

    if not verification_link:
        raise AssertionError(
            f"MailDev verification required for pure E2E; no verification email found for {test_email}"
        )

    try:
        verify_resp = await client.get(verification_link)
    except Exception:
        verify_resp = None

    if not verify_resp or verify_resp.status_code not in (
        status.HTTP_200_OK,
        status.HTTP_302_FOUND,
        status.HTTP_204_NO_CONTENT,
        status.HTTP_202_ACCEPTED,
    ):
        from urllib.parse import parse_qs, urlparse

        try:
            q = urlparse(verification_link).query
            token = parse_qs(q).get("token", [None])[0]
        except Exception:
            token = None
        if token:
            verify_resp = await client.post(
                "/api/auth/verify-email", json={"token": token}
            )

    if not verify_resp or verify_resp.status_code not in (
        status.HTTP_200_OK,
        status.HTTP_202_ACCEPTED,
        status.HTTP_204_NO_CONTENT,
        status.HTTP_302_FOUND,
    ):
        raise AssertionError(
            "Email verification failed; test requires exercising the real verification flow"
        )

    # Login and attach token
    login_resp = await client.post(
        "/api/auth/login", json={"email": test_email, "password": test_password}
    )
    assert login_resp.status_code == status.HTTP_200_OK, (
        "Login failed",
        login_resp.status_code,
        getattr(login_resp, "text", None),
    )
    token = login_resp.json().get("access_token") or login_resp.json().get("token")
    assert token, "Login did not return an access token"
    if hasattr(client, "headers"):
        client.headers.update({"Authorization": f"Bearer {token}"})

    _p("Test user: %s", test_email)

    # Step 4: Subscribe via API to seed quota_limits (exercise subscription flow)
    billing_cycle = _dt.now().strftime("%Y-%m")
    _p(
        "Creating subscription via API for user=%s billing_cycle=%s",
        user_id,
        billing_cycle,
    )
    resp = await client.post("/api/v1/business/subscribe", params={"tier": "starter"})
    _p("Subscribe response=%s body=%s", resp.status_code, getattr(resp, "text", None))
    assert resp.status_code == status.HTTP_200_OK, (
        "Subscribe API failed",
        resp.status_code,
        getattr(resp, "text", None),
    )

    # Wait for quota_limits to be seeded by app
    quota_doc = None
    deadline = time.time() + 10
    while time.time() < deadline:
        quota_doc = await db.quota_limits.find_one(
            {"user_id": user_id, "billing_cycle": billing_cycle}
        )
        if quota_doc:
            break
        await asyncio.sleep(0.5)
    assert quota_doc is not None, (
        "quota_limits not created after subscribing; subscription flow failed to seed quota_limits",
    )

    # ===== 1. GENERATE COMPREHENSIVE UK INVOICE PDF =====
    _p("1. Generating comprehensive UK invoice PDF...")
    from tests.e2e.utils.invoice_generator import \
        generate_comprehensive_uk_invoice_pdf

    pdf_content = generate_comprehensive_uk_invoice_pdf()
    _p("   Generated comprehensive invoice (%s bytes)", len(pdf_content))

    # ===== 2. UPLOAD INVOICE WITH CONSOLIDATED FORMAT REQUEST =====
    _p("2. Uploading invoice with consolidated format request...")
    files = {"file": ("comprehensive_invoice.pdf", pdf_content, "application/pdf")}

    response = await client.post(
        "/api/v1/pipeline/process-invoice",
        files=files,
    )

    assert response.status_code == status.HTTP_200_OK
    upload_response = response.json()
    job_id = upload_response["job_id"]
    assert job_id is not None

    _p("   Job created: %s", job_id)

    # ===== 3. WAIT FOR COMPLETION =====
    _p("3. Waiting for job completion...")
    completed = await wait_for_job_completion_async(
        client,
        job_id,
        timeout_seconds=300,  # Longer timeout for comprehensive invoice
        poll_interval=5,
    )

    assert completed, f"Job {job_id} did not complete within timeout"
    _p("Job %s completed", job_id)

    # ===== 4. TEST: GET RESULT IN CONSOLIDATED FORMAT =====
    _p("4. Testing consolidated format...")
    consolidated_response = await client.get(
        f"/api/v1/pipeline/jobs/{job_id}/result",
        params={"format": "consolidated"},
    )

    assert consolidated_response.status_code == status.HTTP_200_OK
    consolidated_result = consolidated_response.json()

    _p("   ✓ Consolidated format returned successfully")

    # ===== 5. VALIDATE CONSOLIDATED RESPONSE STRUCTURE =====
    _p("5. Validating consolidated response structure...")

    required_sections = [
        "metadata",
        "invoice",
        "validation",
        "business_intelligence",
        "processing_insights",
        "transformed",
    ]

    missing_sections = []
    for section in required_sections:
        if section not in consolidated_result["result"]:
            missing_sections.append(section)

    assert (
        not missing_sections
    ), f"Missing sections in consolidated response: {missing_sections}"
    _p("   ✓ All top-level sections present")

    # ===== 6. VALIDATE METADATA SECTION =====
    _p("6. Validating metadata section...")
    metadata = consolidated_result["result"]["metadata"]
    assert "processing" in metadata
    assert "source" in metadata

    processing_metadata = metadata["processing"]
    assert processing_metadata["job_id"] == job_id
    assert processing_metadata["user_id"] == user_id
    assert processing_metadata["uk_specialized"] == True

    _p("   ✓ Metadata section validated")

    # ===== 7. VALIDATE INVOICE SECTION (Core Data) =====
    invoice = consolidated_result["result"]["invoice"]
    required_invoice_subsections = ["legal", "entities", "transaction"]

    for subsection in required_invoice_subsections:
        assert subsection in invoice, f"Missing invoice subsection: {subsection}"

    # Validate legal requirements
    legal = invoice["legal"]
    assert "identification" in legal
    assert "vat_information" in legal
    assert "monetary" in legal

    # Check for UK-specific fields
    vat_info = legal["vat_information"]
    assert "vat_number" in vat_info
    assert "is_vat_invoice" in vat_info
    assert vat_info["is_vat_invoice"] == True

    # Validate entities
    entities = invoice["entities"]
    assert "supplier" in entities
    assert "customer" in entities

    # Validate supplier structure
    supplier = entities["supplier"]
    assert "identification" in supplier
    assert "address" in supplier
    assert "contact" in supplier

    supplier_id = supplier["identification"]
    assert "name" in supplier_id
    assert "vat_number" in supplier_id

    # Validate transaction
    transaction = invoice["transaction"]
    assert "line_items" in transaction
    assert "summary" in transaction
    assert "payment" in transaction

    _p("   ✓ Invoice section validated")

    # ===== 8. VALIDATE VALIDATION SECTION =====
    _p("8. Validating validation section...")

    validation = consolidated_result["result"]["validation"]
    required_validation_subsections = [
        "hmrc_compliance",
        "quality_scores",
        "issues",
        "suggestions",
    ]

    for subsection in required_validation_subsections:
        assert subsection in validation, f"Missing validation subsection: {subsection}"

    # Validate HMRC compliance structure
    hmrc_compliance = validation["hmrc_compliance"]
    assert "status" in hmrc_compliance
    assert "score" in hmrc_compliance
    assert "details" in hmrc_compliance

    # Validate quality scores
    quality_scores = validation["quality_scores"]
    expected_scores = [
        "extraction_confidence",
        "data_completeness",
        "calculation_accuracy",
        "supplier_verification",
    ]

    for score in expected_scores:
        assert score in quality_scores, f"Missing quality score: {score}"
        if quality_scores[score] is not None:
            assert (
                0 <= quality_scores[score] <= 100
            ), f"Invalid {score} value: {quality_scores[score]}"

    # Validate issues structure
    issues = validation["issues"]
    assert "critical" in issues
    assert "warnings" in issues
    assert "info" in issues

    _p("   ✓ Validation section validated")

    # ===== 9. VALIDATE BUSINESS INTELLIGENCE SECTION =====
    _p("9. Validating business intelligence section...")

    business_intel = consolidated_result["result"]["business_intelligence"]
    required_bi_subsections = [
        "accounting",
        "cash_flow",
        "supplier_insights",
        "vat_optimization",
    ]

    for subsection in required_bi_subsections:
        assert (
            subsection in business_intel
        ), f"Missing business intelligence subsection: {subsection}"

    # Validate accounting insights
    accounting = business_intel["accounting"]
    assert "ready_for_export" in accounting
    assert isinstance(accounting["ready_for_export"], bool)

    # Validate cash flow insights
    cash_flow = business_intel["cash_flow"]
    assert "payment_priority" in cash_flow
    if cash_flow.get("days_until_due") is not None:
        assert isinstance(cash_flow["days_until_due"], (int, float))

    # Validate supplier insights
    supplier_insights = business_intel["supplier_insights"]
    assert "category" in supplier_insights
    assert "recommended_action" in supplier_insights

    # Validate VAT optimization
    vat_optimization = business_intel["vat_optimization"]
    assert "reclaimable_amount" in vat_optimization

    _p("   ✓ Business intelligence section validated")

    # ===== 10. VALIDATE PROCESSING INSIGHTS SECTION =====
    _p("10. Validating processing insights section...")

    processing = consolidated_result["result"]["processing_insights"]
    required_processing_subsections = [
        "extraction_summary",
        "confidence_breakdown",
        "improvement_opportunities",
    ]

    for subsection in required_processing_subsections:
        assert (
            subsection in processing
        ), f"Missing processing insights subsection: {subsection}"

    # Validate extraction summary
    extraction_summary = processing["extraction_summary"]
    assert "methods_used" in extraction_summary
    assert isinstance(extraction_summary["methods_used"], list)

    # Validate confidence breakdown
    confidence_breakdown = processing["confidence_breakdown"]
    assert len(confidence_breakdown) > 0
    for field, confidence in confidence_breakdown.items():
        assert 0 <= confidence <= 1, f"Invalid confidence for {field}: {confidence}"

    _p("   ✓ Processing insights section validated")

    # ===== 11. VALIDATE TRANSFORMED SECTION =====
    _p("11. Validating transformed section...")

    transformed = consolidated_result["result"]["transformed"]
    assert "mtd_compatible" in transformed

    mtd_data = transformed["mtd_compatible"]
    assert "id" in mtd_data
    assert "periodKey" in mtd_data
    assert "totalVatDue" in mtd_data

    _p("   ✓ Transformed section validated")

    # ===== 12. VALIDATE UK-SPECIFIC CONTENT =====
    _p("12. Validating UK-specific content...")

    vat_number = legal["vat_information"].get("vat_number")
    if vat_number:
        assert vat_number.upper().startswith(
            "GB"
        ), f"Invalid UK VAT number format: {vat_number}"
        _p("   ✓ UK VAT number format validated: %s", vat_number)

    currency = legal["monetary"].get("currency")
    assert currency == "GBP", f"Expected GBP currency, got: {currency}"
    _p("   ✓ Currency validated: %s", currency)

    supplier_address = entities["supplier"]["address"]
    if supplier_address.get("raw"):
        assert (
            "postcode" in supplier_address["components"]
            or "postcode" in supplier_address
        )
        _p("   ✓ UK address structure validated")

    hmrc_status = validation["hmrc_compliance"].get("status")
    valid_statuses = ["compliant", "partially_compliant", "non_compliant", "unknown"]
    assert hmrc_status in valid_statuses, f"Invalid HMRC status: {hmrc_status}"
    _p("   ✓ HMRC compliance status: %s", hmrc_status)

    # ===== 13. VALIDATE DATA COMPLETENESS =====
    _p("13. Validating data completeness...")

    extraction_confidence = validation["quality_scores"]["extraction_confidence"]
    data_completeness = validation["quality_scores"]["data_completeness"]

    _p("   Extraction confidence: %s", extraction_confidence)
    _p("   Data completeness: %s", data_completeness)

    if extraction_confidence < 0.5:
        _p("   ⚠ Low extraction confidence - manual review recommended")

    if data_completeness < 60:
        _p("   ⚠ Low data completeness - some fields may be missing")

    # ===== 14. VALIDATE DATABASE CONSISTENCY =====
    _p("14. Validating database consistency...")

    job_doc = await db.pipeline_orchestration_jobs.find_one({"job_id": job_id})

    assert job_doc is not None
    assert job_doc["status"] == "complete"
    assert job_doc["user_id"] == user_id

    if "result" in job_doc and isinstance(job_doc["result"], dict):
        db_result = job_doc["result"]
        if "response_format" in db_result:
            _p("   Database stored format: %s", db_result["response_format"])

    _p("   ✓ Database consistency validated")

    # ===== 15. GENERATE COMPREHENSIVE TEST REPORT =====
    _p("15. Generating test report...")

    test_report = {
        "test_type": "consolidated_response_structure",
        "job_id": job_id,
        "status": "success",
        "sections_validated": {
            "metadata": True,
            "invoice": {"legal": True, "entities": True, "transaction": True},
            "validation": {
                "hmrc_compliance": True,
                "quality_scores": True,
                "issues": True,
                "suggestions": True,
            },
            "business_intelligence": {
                "accounting": True,
                "cash_flow": True,
                "supplier_insights": True,
                "vat_optimization": True,
            },
            "processing_insights": {
                "extraction_summary": True,
                "confidence_breakdown": True,
                "improvement_opportunities": True,
            },
            "transformed": {"mtd_compatible": True},
        },
        "uk_specific_validation": {
            "vat_number_format": vat_number is not None,
            "currency_gbp": currency == "GBP",
            "hmrc_compliance_status": hmrc_status in valid_statuses,
        },
        "quality_metrics": {
            "extraction_confidence": extraction_confidence,
            "data_completeness": data_completeness,
        },
        "extraction_statistics": {
            "supplier_fields_extracted": len(entities["supplier"]["identification"])
            if entities["supplier"]["identification"]
            else 0,
            "line_items_count": len(transaction["line_items"])
            if transaction.get("line_items")
            else 0,
            "vat_rates_detected": len(
                legal["vat_information"].get("vat_rates_present", [])
            ),
        },
    }

    _p("\n=== CONSOLIDATED RESPONSE TEST COMPLETE ===")
    _p("✓ All %s main sections validated", len(required_sections))
    _p("✓ UK-specific fields verified")
    _p("✓ Response structure matches expected format")
    _p("✓ Database consistency maintained")

    _p("\nKey extracted data:")
    _p(
        "  Invoice Number: %s",
        legal["identification"].get("invoice_number", "Not found"),
    )
    _p(
        "  Supplier Name: %s",
        entities["supplier"]["identification"].get("name", "Not found"),
    )
    _p("  Total Amount: %s", legal["monetary"].get("total_amount", "Not found"))
    _p("  HMRC Status: %s", hmrc_status)
    _p(
        "  Ready for Export: %s",
        business_intel["accounting"].get("ready_for_export", False),
    )

    return test_report
