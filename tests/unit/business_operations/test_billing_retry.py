from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from business_operations.services.billing_service import BillingService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_retry_due_invoices_success():
    db = MagicMock()
    invoice = {
        "_id": "inv1",
        "user_id": "u1",
        "billing_cycle": "2026-02",
        "total_amount": 10.0,
        "payment_attempts": [],
        "status": "due",
    }
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[invoice])
    db.billing_invoices.find.return_value = cursor
    db.billing_invoices.update_one = AsyncMock()

    svc = BillingService()
    svc.db = db

    # Mock gateway to succeed
    class FakeGateway:
        def charge(self, user_id, amount, currency, **kwargs):
            return {"success": True, "transaction_id": "tx123", "error": None}

    with patch(
        "business_operations.services.billing_service.get_database_service",
        side_effect=Exception("no"),
    ):
        with patch(
            "business_operations.services.payment_gateway.get_default_gateway",
            return_value=FakeGateway(),
        ):
            res = await svc.retry_due_invoices()
            assert res["retried"] == 1
            assert res["paid"] == 1


@pytest.mark.asyncio
async def test_retry_due_invoices_failure():
    db = MagicMock()
    invoice = {
        "_id": "inv2",
        "user_id": "u2",
        "billing_cycle": "2026-02",
        "total_amount": 20.0,
        "payment_attempts": [],
        "status": "due",
    }
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[invoice])
    db.billing_invoices.find.return_value = cursor
    db.billing_invoices.update_one = AsyncMock()

    svc = BillingService()
    svc.db = db

    # Mock gateway to fail
    class FakeGatewayFail:
        def charge(self, user_id, amount, currency, **kwargs):
            return {"success": False, "transaction_id": None, "error": "card_declined"}

    with patch(
        "business_operations.services.payment_gateway.get_default_gateway",
        return_value=FakeGatewayFail(),
    ):
        res = await svc.retry_due_invoices()
        assert res["retried"] == 1
        assert res["paid"] == 0
        assert res["failed"] == 1
