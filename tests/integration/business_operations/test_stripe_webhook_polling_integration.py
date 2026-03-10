import asyncio
import hashlib
import hmac
import json
import os
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from httpx import AsyncClient

# Try to reuse existing test bootstrap helper if available; otherwise fall back to creating
# an AsyncClient using the FastAPI app in-process. This keeps the test portable across
# different test harnesses (CI/docker vs local runs).
try:
    from tests.integration.conftest import get_test_client  # type: ignore
except Exception:
    get_test_client = None

pytestmark = pytest.mark.integration


def _build_stripe_signature_header(payload_bytes: bytes, secret: str) -> str:
    """Build a Stripe-compatible signature header for test events.

    This uses the standard approach: t=<timestamp>,v1=<hmac_sha256(timestamp + '.' + payload)>
    and mirrors how stripe's webhook verification expects the header.
    """
    timestamp = str(int(time.time()))
    signed_payload = timestamp.encode() + b"." + payload_bytes
    sig = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={sig}"


async def _make_test_client():
    """Return an AsyncClient for tests. Prefer project helper if present.

    If the project's helper returns a networked client (no .app attribute), close it
    and fall back to creating an in-process AsyncClient(app=app) so tests that need
    access to app.state (for _test_db) can run.
    """
    # Attempt project helper first
    if get_test_client is not None:
        try:
            client = await get_test_client()
            # If helper returned an in-process client that exposes the FastAPI app,
            # reuse it (it will allow access to client.app.state._test_db).
            if hasattr(client, "app"):
                return client
            # If client doesn't expose the app (network client), close and ignore it.
            try:
                await client.aclose()
            except Exception:
                pass
            # continue to fallback below
        except Exception:
            # If helper fails for any reason, ignore and continue to fallback.
            pass

    # Fallback: import the app and create an in-process AsyncClient
    try:
        from app.main import app
    except Exception:
        raise RuntimeError(
            "Cannot import app for test client; ensure tests run in project context"
        )

    client = AsyncClient(app=app, base_url="http://test")
    return client


def wait_for_invoice_paid_sync(db, invoice_number, timeout=5):
    import time

    start = time.time()
    while time.time() - start < timeout:
        inv = db.billing_invoices.find_one({"invoice_number": invoice_number})
        if inv and inv.get("status") == "paid":
            return True
        time.sleep(0.2)
    return False


@pytest.mark.asyncio
async def test_stripe_webhook_post_and_poll():
    client = await _make_test_client()

    # Access the test DB from the client if the helper exposes it; otherwise try
    # to import test Mongo client fixtures. Many helpers attach a _test_db to the
    # TestClient/App state when bootstrap runs in the test harness.
    db = None
    # Primary: client.app.state._test_db (in-process AsyncClient)
    if hasattr(client, "app"):
        db = getattr(client.app.state, "_test_db", None)
    # Secondary: client.state (some helpers attach state directly on client)
    if db is None and hasattr(client, "state"):
        db = getattr(client.state, "_test_db", None)

    # Tertiary: infrastructure registry used by initialize_infrastructure fixture
    if db is None:
        try:
            from ocr_engine.config.infrastructure.registry import (
                infrastructure_registry,
            )

            db = infrastructure_registry.get("mongodb_database")
        except Exception:
            db = None

    # Quaternary: direct AsyncIOMotorClient fallback using env vars (useful in CI/docker)
    if db is None:
        try:
            # Import here to avoid adding motor to test runner unless necessary
            from motor.motor_asyncio import AsyncIOMotorClient

            mongodb_uri = os.getenv("MONGODB_URI", "mongodb://test-mongodb:27017")
            mongodb_db = os.getenv("MONGODB_DB", "ocr_test")
            client_m = AsyncIOMotorClient(mongodb_uri)
            db = client_m[mongodb_db]
        except Exception:
            db = None

    if db is None:
        # Try to import e2e fixture helpers to get DB client (best-effort fallback)
        try:
            from tests.e2e.conftest import test_mongodb_client  # type: ignore

            # If we imported the fixture function, call it is not straightforward here
            # so prefer raising a clear error to the test runner to configure the helper.
        except Exception:
            raise RuntimeError(
                "Test DB not available on client.app.state._test_db or infrastructure registry; ensure test harness initializes infrastructure"
            )

    invoice_number = "INT-POLL-001"
    user_id = "poll-user"

    # Clean any existing invoice documents with the same invoice_number to avoid duplicate-key errors
    try:
        # Some DB fakes may not implement delete_many; guard accordingly
        if hasattr(db, "billing_invoices") and hasattr(
            db.billing_invoices, "delete_many"
        ):
            await db.billing_invoices.delete_many({"invoice_number": invoice_number})
    except Exception:
        # If cleanup fails, continue — the subsequent insert will surface the real error to the test runner
        pass

    # Insert invoice directly into DB (async)
    await db.billing_invoices.insert_one(
        {
            "invoice_number": invoice_number,
            "user_id": user_id,
            "status": "due",
            "payment_attempts": [],
            "total_amount": 5.0,
        }
    )

    payload = {
        "type": "invoice.payment_succeeded",
        "data": {
            "object": {
                "id": "evt_poll_1",
                "number": invoice_number,
                "metadata": {"invoice_number": invoice_number, "user_id": user_id},
            }
        },
    }

    payload_bytes = json.dumps(payload).encode()

    headers = {"Content-Type": "application/json"}
    webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET")
    if webhook_secret:
        # Build a Stripe-compatible signature header so the app can verify using
        # stripe.Webhook.construct_event (or manual HMAC verification).
        headers["Stripe-Signature"] = _build_stripe_signature_header(
            payload_bytes, webhook_secret
        )

    # Post the webhook event
    # Ensure the application's dependency provider returns our test DB instance
    with patch(
        "ocr_engine.config.dependencies.get_database_service",
        return_value=SimpleNamespace(database=db),
    ):
        res = await client.post(
            "/api/v1/business/webhooks/stripe", content=payload_bytes, headers=headers
        )
    assert res.status_code == 200

    # Poll DB (or invoices endpoint) until status becomes paid
    paid = False
    for _ in range(20):
        inv = await db.billing_invoices.find_one({"invoice_number": invoice_number})
        if inv and inv.get("status") == "paid":
            paid = True
            break
        await asyncio.sleep(0.2)

    await client.aclose()

    assert paid
