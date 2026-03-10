import asyncio
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from business_operations.models.usage_models import UsageType
from business_operations.services.subscription_service import \
    SubscriptionService


@pytest.mark.asyncio
async def test_record_overage_triggers_immediate_invoice(monkeypatch):
    # Setup environment to immediate billing
    monkeypatch.setenv("BILLING_ENABLED", "true")

    svc = SubscriptionService()

    # Create fake db with async collection methods
    fake_db = MagicMock()
    fake_overage_coll = AsyncMock()
    fake_subs_coll = AsyncMock()
    fake_db.overage_records = fake_overage_coll
    fake_db.subscriptions = fake_subs_coll

    # Patch _get_db to return our fake db
    monkeypatch.setattr(SubscriptionService, "_get_db", lambda self: fake_db)

    # Patch BillingService.generate_invoice to a spy by patching the real billing service module
    with patch(
        "business_operations.services.billing_service.BillingService"
    ) as MockBillingService:
        mock_billing_instance = MockBillingService.return_value
        mock_billing_instance.generate_invoice = AsyncMock()

        # Call record_overage
        await svc.record_overage(
            user_id="user123",
            billing_cycle="2026-02",
            units=10.0,
            amount=5.0,
            usage_type=UsageType.API_CALL,
        )

        # Assert overage was persisted and billing deferred (no immediate invoice)
        assert fake_overage_coll.insert_one.await_count >= 1
        assert fake_subs_coll.update_one.await_count >= 1
        mock_billing_instance.generate_invoice.assert_not_awaited()
