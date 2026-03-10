from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from business_operations.services.billing_service import BillingService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_generate_invoice_from_pending_overage_resets_subscription():
    # Arrange
    db = MagicMock()
    # usage_records -> empty
    usage_cursor = MagicMock()
    usage_cursor.to_list = AsyncMock(return_value=[])
    db.usage_records.find.return_value = usage_cursor

    # subscription has pending overage
    db.subscriptions.find_one = AsyncMock(
        return_value={
            "user_id": "user_ping",
            "pending_overage_amount": 42.0,
            "pending_overage_units": 2,
        }
    )

    # users.find_one returns None (optional)
    db.users.find_one = AsyncMock(return_value=None)

    # billing_invoices.insert_one returns a result
    db.billing_invoices.insert_one = AsyncMock(
        return_value=MagicMock(inserted_id="inv1")
    )

    # subscriptions.update_one should be awaited to reset pending fields
    db.subscriptions.update_one = AsyncMock(return_value=MagicMock())

    svc = BillingService()

    # Act
    invoice = await svc.generate_invoice("user_ping", "2026-02", db=db)

    # Assert
    assert invoice is not None
    db.billing_invoices.insert_one.assert_awaited()
    db.subscriptions.update_one.assert_awaited_with(
        {"user_id": "user_ping"},
        {"$set": {"pending_overage_amount": 0, "pending_overage_units": 0}},
    )


@pytest.mark.asyncio
async def test_generate_invoice_with_usage_records_creates_invoice():
    db = MagicMock()

    # usage_records -> one record
    usage_record = {"_id": "rid1", "total_cost": 15.5}
    usage_cursor = MagicMock()
    usage_cursor.to_list = AsyncMock(return_value=[usage_record])
    db.usage_records.find.return_value = usage_cursor

    db.users.find_one = AsyncMock(return_value={})
    db.billing_invoices.insert_one = AsyncMock(
        return_value=MagicMock(inserted_id="inv2")
    )

    svc = BillingService()

    invoice = await svc.generate_invoice("user_with_usage", "2026-02", db=db)

    assert invoice is not None
    db.billing_invoices.insert_one.assert_awaited()


@pytest.mark.asyncio
async def test_generate_invoices_for_billing_cycle_skips_existing_invoice():
    # Setup: subscription exists but invoice already exists for cycle
    db = MagicMock()

    sub = {"user_id": "user_exists", "pending_overage_amount": 10.0, "tier": "starter"}
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[sub])
    db.subscriptions.find.return_value = cursor

    # existing invoice present
    db.billing_invoices.find_one = AsyncMock(
        return_value={"invoice_number": "INV-EXIST"}
    )

    # Patch BillingService.generate_invoice to ensure it's not called
    svc = BillingService()
    svc.db = db

    with patch.object(BillingService, "generate_invoice", new=AsyncMock()) as gen_inv:
        summary = await svc.generate_invoices_for_billing_cycle("2026-02")

        assert summary["created"] == 0
        assert summary["errors"] == []
        gen_inv.assert_not_awaited()
