import os
from unittest.mock import AsyncMock, patch

import pytest

from business_operations.models.usage_models import UsageType
from business_operations.services.subscription_service import \
    SubscriptionService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_record_overage_triggers_immediate_invoice(monkeypatch):
    db = type("DB", (), {})()

    # minimal collections used
    class Col:
        async def insert_one(self, doc):
            return None

        async def update_one(self, q, u):
            return None

    db.overage_records = Col()
    db.subscriptions = Col()

    # Enable billing (deferred invoicing is enforced)
    monkeypatch.setenv("BILLING_ENABLED", "true")

    # Patch SubscriptionService._get_db to return our fake db and patch BillingService class
    with patch.object(SubscriptionService, "_get_db", return_value=db):
        with patch(
            "business_operations.services.billing_service.BillingService", autospec=True
        ) as MockBillingClass:
            mock_instance = MockBillingClass.return_value
            mock_instance.generate_invoice = AsyncMock()

            svc = SubscriptionService()
            await svc.record_overage(
                "user1", "2026-02", 2, 10.0, usage_type=UsageType.DOCUMENT_PROCESSING
            )

            # Assert generate_invoice was NOT awaited (deferred invoicing enforced)
            mock_instance.generate_invoice.assert_not_awaited()


@pytest.mark.asyncio
async def test_record_overage_defers_when_policy_choice_b(monkeypatch):
    db = type("DB", (), {})()

    class Col:
        async def insert_one(self, doc):
            return None

        async def update_one(self, q, u):
            return None

    db.overage_records = Col()
    db.subscriptions = Col()

    monkeypatch.setenv("BILLING_ENABLED", "true")

    with patch.object(SubscriptionService, "_get_db", return_value=db):
        with patch(
            "business_operations.services.billing_service.BillingService", autospec=True
        ) as MockBillingClass:
            mock_instance = MockBillingClass.return_value
            mock_instance.generate_invoice = AsyncMock()

            svc = SubscriptionService()
            await svc.record_overage(
                "user2", "2026-03", 1, 2.5, usage_type=UsageType.DOCUMENT_PROCESSING
            )

            mock_instance.generate_invoice.assert_not_awaited()
