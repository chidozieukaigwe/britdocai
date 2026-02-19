import pytest
import os
from unittest.mock import AsyncMock, patch

from business_operations.services.subscription_service import SubscriptionService
from business_operations.services.billing_service import BillingService
from business_operations.models.usage_models import UsageType

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_record_overage_triggers_immediate_invoice(monkeypatch):
    # Arrange: set env to immediate policy and enable billing
    monkeypatch.setenv('BILLING_OVERAGE_POLICY', 'immediate')
    monkeypatch.setenv('BILLING_ENABLED', 'true')

    svc = SubscriptionService()

    # Patch BillingService.generate_invoice to be an AsyncMock so we can assert it was awaited
    fake_generate = AsyncMock(return_value=None)

    with patch('business_operations.services.billing_service.BillingService.generate_invoice', fake_generate):
        # Act: call record_overage
        await svc.record_overage('user-1', '2026-02', units=2, amount=10.0, usage_type=UsageType.DOCUMENT_PROCESSING, usage_record_id='u123')

    # Assert: BillingService.generate_invoice called once with the user and billing cycle
    fake_generate.assert_called_once_with('user-1', '2026-02', )

