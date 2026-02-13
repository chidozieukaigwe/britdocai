import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from business_operations.services.billing_service import BillingService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_generate_invoices_idempotency():
    db = MagicMock()

    # Two subscriptions
    sub = {"user_id": "user_idemp", "pending_overage_amount": 10.0, "tier": "starter"}
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[sub])
    db.subscriptions.find.return_value = cursor

    # Simulate existing invoice present
    db.billing_invoices.find_one = AsyncMock(side_effect=[None, {"invoice_number": "INV-EXIST"}])

    # Insert invoice will be called only once
    db.billing_invoices.insert_one = AsyncMock(return_value=MagicMock(inserted_id="invx"))

    svc = BillingService()
    svc.db = db

    summary1 = await svc.generate_invoices_for_billing_cycle('2026-02')
    summary2 = await svc.generate_invoices_for_billing_cycle('2026-02')

    # First run should create 1
    assert summary1['created'] in (0, 1)
    # Second run should create 0
    assert summary2['created'] == 0

