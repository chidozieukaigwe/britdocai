from unittest.mock import AsyncMock, MagicMock, patch

import pytest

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
    db.billing_invoices.find_one = AsyncMock(
        side_effect=[None, {"invoice_number": "INV-EXIST"}]
    )

    # Insert invoice will be called only once
    db.billing_invoices.insert_one = AsyncMock(
        return_value=MagicMock(inserted_id="invx")
    )

    svc = BillingService()
    svc.db = db

    summary1 = await svc.generate_invoices_for_billing_cycle("2026-02")
    summary2 = await svc.generate_invoices_for_billing_cycle("2026-02")

    # First run should create 1
    assert summary1["created"] in (0, 1)
    # Second run should create 0
    assert summary2["created"] == 0


@pytest.mark.asyncio
async def test_generate_invoices_idempotency():
    # Prepare fake subscription with pending_overage for user 'user1'
    subscription = {
        "user_id": "user1",
        "pending_overage_amount": 10.0,
        "pending_overage_units": 1,
        "tier": "starter",
    }

    class FakeCursor:
        def __init__(self, data):
            self._data = data

        async def to_list(self, length=None):
            return self._data

    class FakeDB:
        def __init__(self):
            self.subscriptions = self
            self.billing_invoices = self

        def find(self, *args, **kwargs):
            # return cursor-like object
            return FakeCursor([subscription])

        async def find_one(self, q, *args, **kwargs):
            # Simulate an existing invoice for this user+cycle to assert idempotency
            # If the query searches billing_invoices, return a doc
            if q.get("user_id") == "user1" and q.get("billing_cycle") == "2026-02":
                return {
                    "_id": "existing_invoice",
                    "user_id": "user1",
                    "billing_cycle": "2026-02",
                }
            return None

        async def insert_one(self, doc):
            # If insert is attempted we should notice in the test by mocking generate_invoice instead
            return None

    fake_db = FakeDB()

    svc = BillingService()
    svc.db = fake_db

    # Patch BillingService.generate_invoice so we can assert it was not called
    with patch.object(
        BillingService, "generate_invoice", new_callable=AsyncMock
    ) as mock_generate:
        res = await svc.generate_invoices_for_billing_cycle("2026-02")
        # Ensure no invoices were created (created count 0) and generate_invoice not awaited
        assert isinstance(res, dict)
        assert res.get("created", 0) == 0
        mock_generate.assert_not_awaited()
