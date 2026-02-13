import os
import pytest
from unittest.mock import patch, AsyncMock
from business_operations.services.subscription_service import SubscriptionService

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_record_overage_triggers_immediate_invoice(monkeypatch):
    db = type('DB', (), {})()
    # minimal collections used
    class Col:
        async def insert_one(self, doc):
            return None
        async def update_one(self, q, u):
            return None
    db.overage_records = Col()
    db.subscriptions = Col()

    # Patch get_database_service to return this db
    with patch('ocr_engine.config.dependencies.get_database_service', return_value=type('S', (), {'database': db})):
        svc = SubscriptionService()
        # Set env to immediate policy and billing enabled
        monkeypatch.setenv('BILLING_OVERAGE_POLICY', 'immediate')
        monkeypatch.setenv('BILLING_ENABLED', 'true')

        # Patch BillingService.generate_invoice to observe calls
        with patch('business_operations.services.billing_service.BillingService.generate_invoice', new_callable=AsyncMock) as mock_generate:
            await svc.record_overage('user1', '2026-02', 2, 10.0, usage_type=type('U', (), {'value': 'document'}) )
            assert mock_generate.await_count >= 1

