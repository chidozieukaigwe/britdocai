import asyncio
import hashlib
import hmac
import json
import os
import time
from types import SimpleNamespace

import pytest
from httpx import AsyncClient

# Import the shared integration test helpers (async context manager)
from tests.integration.conftest import get_test_client

pytestmark = pytest.mark.integration


def _build_stripe_signature_header(payload_bytes: bytes, secret: str) -> str:
    timestamp = str(int(time.time()))
    signed_payload = timestamp.encode() + b"." + payload_bytes
    sig = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={sig}"


async def _make_test_client():
    # Prefer project helper
    try:
        client = await get_test_client()
        if hasattr(client, "app"):
            return client
        try:
            await client.aclose()
        except Exception:
            pass
    except Exception:
        pass

    # Fallback to in-process client
    from app.main import app

    return AsyncClient(app=app, base_url="http://test")


@pytest.mark.asyncio
async def test_stripe_webhook_double_post_integration(test_mongodb_client):
    """E2E: Post the same signed Stripe invoice.payment_succeeded event twice and
    assert that only one payment_attempt is created (idempotency by tx id).
    """
    async with get_test_client() as client:
        # Create a draft invoice in the test DB with known invoice_number
        invoice_number = "INT-DOUBLE-001"
        user_id = "test-user-double"

        db = test_mongodb_client

        # Ensure clean state
        try:
            await db.billing_invoices.delete_many({"invoice_number": invoice_number})
        except Exception:
            pass

        await db.billing_invoices.insert_one(
            {
                # include an explicit _id in the test DB document so webhook
                # processing that expects invoice['_id'] will work with in-memory
                # or mocked DB implementations used by the test harness.
                "_id": invoice_number,
                "invoice_number": invoice_number,
                "user_id": user_id,
                "status": "due",
                "payment_attempts": [],
                "total_amount": 10.0,
            }
        )

        payload = {
            "type": "invoice.payment_succeeded",
            "data": {
                "object": {
                    "id": "evt_double_1",
                    "number": invoice_number,
                    "metadata": {"invoice_number": invoice_number, "user_id": user_id},
                }
            },
        }

        payload_bytes = json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"}
        webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET")
        if webhook_secret:
            headers["Stripe-Signature"] = _build_stripe_signature_header(
                payload_bytes, webhook_secret
            )

        # Ensure the application's dependency provider returns our test DB instance
        from unittest.mock import patch

        with patch(
            "ocr_engine.config.dependencies.get_database_service",
            return_value=SimpleNamespace(database=db),
        ):
            res1 = await client.post(
                "/api/v1/business/webhooks/stripe",
                content=payload_bytes,
                headers=headers,
            )
            assert res1.status_code == 200

            res2 = await client.post(
                "/api/v1/business/webhooks/stripe",
                content=payload_bytes,
                headers=headers,
            )
            assert res2.status_code == 200

        inv = await db.billing_invoices.find_one({"invoice_number": invoice_number})
        attempts = inv.get("payment_attempts", [])
        assert len(attempts) == 1
        assert attempts[0]["transaction_id"] in ("evt_double_1", "payment_intent")
