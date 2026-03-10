from types import SimpleNamespace

import pytest

from tests.integration.conftest import get_test_client


@pytest.mark.asyncio
@pytest.mark.integration
async def test_stripe_invoice_payment_succeeded_updates_invoice(test_mongodb_client):
    # Insert a draft invoice into the real test DB
    invoice = {
        "invoice_number": "INV-INT",
        "user_id": "user-1",
        "billing_cycle": "2026-02",
        "status": "due",
        "payment_attempts": [],
        "total_amount": 1.0,
    }
    await test_mongodb_client.billing_invoices.insert_one(invoice)

    event = {
        "type": "invoice.payment_succeeded",
        "data": {
            "object": {
                "id": "pi_int_123",
                "metadata": {
                    "invoice_number": "INV-INT",
                    "user_id": "user-1",
                    "billing_cycle": "2026-02",
                },
            }
        },
    }

    # Instead of patching the DB factory (which may be evaluated in a different
    # execution context for the in-process FastAPI app), override the
    # `get_stripe_event_processor` provider so the app will call a processor
    # bound to our test Motor DB. This avoids racey cross-thread patching.
    from unittest.mock import patch

    from business_operations.services.webhook_service import \
        process_stripe_event

    # Provide an async processor with the correct signature (db, payload) that
    # delegates to the real service bound to the test MongoDB. Patch the
    # dependency to return this callable when awaited by the route.
    async def _fake_processor(db, payload):
        return await process_stripe_event(test_mongodb_client, payload)

    async with get_test_client() as client:
        with patch(
            "business_operations.api.v1.business_operations.get_stripe_event_processor",
            return_value=_fake_processor,
        ):
            res = await client.post("/api/v1/business/webhooks/stripe", json=event)

    assert res.status_code == 200

    updated = await test_mongodb_client.billing_invoices.find_one(
        {"invoice_number": "INV-INT"}
    )
    assert updated is not None
    assert updated.get("status") == "paid"
    assert len(updated.get("payment_attempts", [])) == 1
    assert updated["payment_attempts"][0].get("success") is True
