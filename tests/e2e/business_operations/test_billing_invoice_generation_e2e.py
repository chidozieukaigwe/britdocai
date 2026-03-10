import asyncio

import pytest

from business_operations.services.billing_service import BillingService

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_generate_invoices_from_pending_overage(
    test_mongodb_client, initialize_infrastructure
):
    # Prepare a subscription with pending overage
    user_id = "pending_user"
    await test_mongodb_client.subscriptions.delete_many({"user_id": user_id})
    await test_mongodb_client.billing_invoices.delete_many({"user_id": user_id})

    # Insert subscription with pending overage
    await test_mongodb_client.subscriptions.insert_one(
        {
            "user_id": user_id,
            "tier": "starter",
            "pending_overage_amount": 25.0,
            "pending_overage_units": 5,
            "monthly_api_credits": 100,
        }
    )

    svc = BillingService()
    svc.db = test_mongodb_client

    summary = await svc.generate_invoices_for_billing_cycle("2026-02")
    assert isinstance(summary, dict)
    # Expect at least one invoice created for our user
    inv = await test_mongodb_client.billing_invoices.find_one(
        {"user_id": user_id, "billing_cycle": "2026-02"}
    )
    assert inv is not None
    assert inv.get("total_amount", 0) >= 25.0
