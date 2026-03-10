from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from business_operations.services.billing_service import BillingService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_generate_invoices_creates_for_pending_overage():
    fake_db = MagicMock()

    # subscription cursor
    sub = {
        "user_id": "user1",
        "pending_overage_amount": 15.0,
        "pending_overage_units": 3,
        "tier": "starter",
        "monthly_price": 29.99,
    }
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[sub])
    fake_db.subscriptions.find.return_value = cursor

    # no existing invoice
    fake_db.billing_invoices.find_one = AsyncMock(return_value=None)

    # patch get_database_service to return our fake db
    with patch(
        "business_operations.services.billing_service.get_database_service"
    ) as get_db:
        get_db.return_value.database = fake_db

        svc = BillingService()
        # patch generate_invoice on the instance/class to avoid depending on usage_records
        with patch.object(
            BillingService, "generate_invoice", new=AsyncMock(return_value=MagicMock())
        ) as gen_inv:
            summary = await svc.generate_invoices_for_billing_cycle("2026-02")

            assert isinstance(summary, dict)
            assert summary.get("created") == 1
            assert summary.get("errors") == []
            gen_inv.assert_awaited_once()


@pytest.mark.asyncio
async def test_generate_invoices_skips_existing_invoice():
    fake_db = MagicMock()

    sub = {
        "user_id": "user2",
        "pending_overage_amount": 5.0,
        "pending_overage_units": 1,
        "tier": "starter",
        "monthly_price": 29.99,
    }
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[sub])
    fake_db.subscriptions.find.return_value = cursor

    # simulate existing invoice
    fake_db.billing_invoices.find_one = AsyncMock(
        return_value={"invoice_number": "INV-EXIST"}
    )

    with patch(
        "business_operations.services.billing_service.get_database_service"
    ) as get_db:
        get_db.return_value.database = fake_db

        svc = BillingService()
        with patch.object(
            BillingService, "generate_invoice", new=AsyncMock(return_value=MagicMock())
        ) as gen_inv:
            summary = await svc.generate_invoices_for_billing_cycle("2026-02")

            assert isinstance(summary, dict)
            assert summary.get("created") == 0
            assert summary.get("errors") == []
            gen_inv.assert_not_awaited()
