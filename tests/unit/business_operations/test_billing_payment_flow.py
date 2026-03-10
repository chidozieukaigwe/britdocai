import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from business_operations.services.billing_service import BillingService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_generate_invoice_records_payment_success(monkeypatch):
    # Prepare fake db
    db = MagicMock()
    # Create a mock cursor with to_list coroutine
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[])
    db.usage_records.find = MagicMock(return_value=cursor)

    # setup subscription with pending overage
    db.subscriptions.find_one = AsyncMock(
        return_value={
            "user_id": "u1",
            "pending_overage_amount": 50.0,
            "pending_overage_units": 5,
        }
    )
    db.users.find_one = AsyncMock(return_value={"_id": "u1"})
    insert_result = MagicMock()
    insert_result.inserted_id = "inv1"
    db.billing_invoices.insert_one = AsyncMock(return_value=insert_result)
    db.billing_invoices.update_one = AsyncMock()

    svc = BillingService()
    svc.db = db

    # Force billing enabled
    monkeypatch.setenv("BILLING_ENABLED", "true")

    class FakeGateway:
        def charge(self, user_id, amount, currency, **kwargs):
            return {"success": True, "transaction_id": "tx_success", "error": None}

    with patch(
        "business_operations.services.payment_gateway.get_default_gateway",
        return_value=FakeGateway(),
    ):
        invoice = await svc.generate_invoice("u1", "2026-02")
        assert invoice is not None
        # After success, invoice.status should be 'paid'
        assert getattr(invoice, "status", None) == "paid"
        # DB update called to push payment_attempts and set status
        assert db.billing_invoices.update_one.await_count >= 1


@pytest.mark.asyncio
async def test_generate_invoice_records_payment_failure(monkeypatch):
    db = MagicMock()
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[])
    db.usage_records.find = MagicMock(return_value=cursor)

    db.subscriptions.find_one = AsyncMock(
        return_value={
            "user_id": "u2",
            "pending_overage_amount": 30.0,
            "pending_overage_units": 3,
        }
    )
    db.users.find_one = AsyncMock(return_value={"_id": "u2"})
    insert_result = MagicMock()
    insert_result.inserted_id = "inv2"
    db.billing_invoices.insert_one = AsyncMock(return_value=insert_result)
    db.billing_invoices.update_one = AsyncMock()

    svc = BillingService()
    svc.db = db

    monkeypatch.setenv("BILLING_ENABLED", "true")

    class FakeGatewayFail:
        def charge(self, user_id, amount, currency, **kwargs):
            return {"success": False, "transaction_id": None, "error": "card_declined"}

    with patch(
        "business_operations.services.payment_gateway.get_default_gateway",
        return_value=FakeGatewayFail(),
    ):
        invoice = await svc.generate_invoice("u2", "2026-02")
        assert invoice is not None
        assert getattr(invoice, "status", None) == "due"
        assert db.billing_invoices.update_one.await_count >= 1
