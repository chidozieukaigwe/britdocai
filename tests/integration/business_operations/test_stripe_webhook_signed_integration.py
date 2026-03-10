import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

# Use the async test client and test mongodb fixture from integration.conftest
from tests.integration.conftest import (get_test_client,  # type: ignore
                                        test_mongodb_client)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_stripe_invoice_payment_succeeded_signed(test_mongodb_client):
    # Prepare a real Motor-backed collection document
    invoice = {
        "invoice_number": "INV-SIGNED-1",
        "user_id": "user-1",
        "billing_cycle": "2026-02",
        "status": "draft",
        "payment_attempts": [],
        "total_amount": 100,
    }
    await test_mongodb_client.billing_invoices.insert_one(invoice)

    event = {
        "id": "evt_signed_test",
        "type": "invoice.payment_succeeded",
        "data": {
            "object": {
                "id": "stripe_inv_1",
                "metadata": {"invoice_number": "INV-SIGNED-1"},
                "amount_paid": 100,
            }
        },
    }

    body = json.dumps(event)
    secret = "whsec_test"
    timestamp = int(time.time())
    signed_payload = f"{timestamp}.{body}"
    sig = hmac.new(
        secret.encode("utf-8"), signed_payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    sig_header = f"t={timestamp},v1={sig}"

    fake_service = SimpleNamespace(database=test_mongodb_client)

    with patch(
        "ocr_engine.config.dependencies.get_database_service", return_value=fake_service
    ):
        async with get_test_client() as client:
            res = await client.post(
                "/api/v1/business/webhooks/stripe",
                data=body,
                headers={
                    "Stripe-Signature": sig_header,
                    "Content-Type": "application/json",
                },
            )

    assert res.status_code == 200
    updated = await test_mongodb_client.billing_invoices.find_one(
        {"invoice_number": "INV-SIGNED-1"}
    )
    assert updated["status"] == "paid"
    assert len(updated.get("payment_attempts", [])) == 1
    assert updated["payment_attempts"][0]["success"] is True


@pytest.mark.integration
@pytest.mark.asyncio
async def test_stripe_invoice_payment_succeeded_signed_with_sdk(
    test_mongodb_client, monkeypatch
):
    """
    Variant using stripe SDK to generate signed header when available. Skips if stripe not installed.
    """
    try:
        import stripe  # type: ignore
    except Exception:
        pytest.skip("stripe SDK not installed; skipping real-signed webhook test")

    invoice = {
        "invoice_number": "INV-SDK-1",
        "user_id": "user-1",
        "billing_cycle": "2026-02",
        "status": "draft",
        "payment_attempts": [],
        "total_amount": 100,
    }
    await test_mongodb_client.billing_invoices.insert_one(invoice)

    event = {
        "id": "evt_signed_sdk_test",
        "type": "invoice.payment_succeeded",
        "data": {
            "object": {
                "id": "stripe_inv_sdk_1",
                "metadata": {"invoice_number": "INV-SDK-1"},
                "amount_paid": 100,
            }
        },
    }

    body = json.dumps(event)

    secret = "whsec_test"
    timestamp = int(time.time())
    # Ensure the route takes the SDK verification path by setting the webhook secret in env
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", secret)
    try:
        sig_header = (
            stripe.WebhookSignature._make_header(timestamp, body, secret)
            if hasattr(stripe, "WebhookSignature")
            else None
        )
    except Exception:
        sig_header = None

    if not sig_header:
        try:
            sig_header = stripe.Webhook.generate_test_header(
                payload=body, secret=secret, timestamp=timestamp
            )
        except Exception:
            signed_payload = f"{timestamp}.{body}"
            sig = hmac.new(
                secret.encode("utf-8"), signed_payload.encode("utf-8"), hashlib.sha256
            ).hexdigest()
            sig_header = f"t={timestamp},v1={sig}"

    fake_service = SimpleNamespace(database=test_mongodb_client)

    with patch(
        "ocr_engine.config.dependencies.get_database_service", return_value=fake_service
    ):
        async with get_test_client() as client:
            res = await client.post(
                "/api/v1/business/webhooks/stripe",
                data=body,
                headers={
                    "Stripe-Signature": sig_header,
                    "Content-Type": "application/json",
                },
            )

    assert res.status_code == 200
    updated = await test_mongodb_client.billing_invoices.find_one(
        {"invoice_number": "INV-SDK-1"}
    )
    assert updated["status"] == "paid"
    assert len(updated.get("payment_attempts", [])) == 1
    assert updated["payment_attempts"][0]["success"] is True
