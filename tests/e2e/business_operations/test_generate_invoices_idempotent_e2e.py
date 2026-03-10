import pytest

from business_operations.services.billing_service import BillingService

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_generate_invoices_idempotent(
    test_mongodb_client, initialize_infrastructure
):
    user_id = "idempotent_user"
    billing_cycle = "2026-02"

    # Cleanup
    await test_mongodb_client.subscriptions.delete_many({"user_id": user_id})
    await test_mongodb_client.billing_invoices.delete_many({"user_id": user_id})

    # Insert subscription with pending overage
    await test_mongodb_client.subscriptions.insert_one(
        {
            "user_id": user_id,
            "tier": "starter",
            "pending_overage_amount": 40.0,
            "pending_overage_units": 2,
        }
    )

    svc = BillingService()
    svc.db = test_mongodb_client

    # First run
    summary1 = await svc.generate_invoices_for_billing_cycle(billing_cycle)
    assert isinstance(summary1, dict)
    # Second run should not create duplicate invoices
    summary2 = await svc.generate_invoices_for_billing_cycle(billing_cycle)
    assert isinstance(summary2, dict)

    # Verify only one invoice exists
    invs = await test_mongodb_client.billing_invoices.find(
        {"user_id": user_id, "billing_cycle": billing_cycle}
    ).to_list(length=10)
    assert len(invs) == 1

    # Cleanup
    await test_mongodb_client.subscriptions.delete_many({"user_id": user_id})
    await test_mongodb_client.billing_invoices.delete_many({"user_id": user_id})
