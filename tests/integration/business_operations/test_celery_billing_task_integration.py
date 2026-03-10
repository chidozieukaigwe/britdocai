from unittest.mock import AsyncMock, patch

import pytest

from src.business_operations.tasks.celery_tasks import \
    generate_monthly_invoices

pytestmark = pytest.mark.integration


def test_generate_monthly_invoices_calls_billing_service(monkeypatch):
    # Patch the BillingService.generate_invoices_for_billing_cycle to be an AsyncMock
    with patch(
        "business_operations.services.billing_service.BillingService.generate_invoices_for_billing_cycle",
        new_callable=AsyncMock,
    ) as mock_gen:
        # Call the celery task directly (it will create its own event loop internally)
        res = generate_monthly_invoices("2026-02")

        # Ensure the mocked async method was awaited
        mock_gen.assert_awaited()
