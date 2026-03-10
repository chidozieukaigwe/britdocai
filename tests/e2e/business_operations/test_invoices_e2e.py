import pytest

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_get_my_invoices(
    test_user_data,
    test_mongodb_client,
    initialize_infrastructure,
    clean_test_environment,
):
    """Call the `get_my_invoices` route function directly with an injected BillingService backed by the test DB."""
    from business_operations.api.v1.business_operations import get_my_invoices
    from business_operations.services.billing_service import BillingService

    user = test_user_data["user"]
    user_id = test_user_data["user_id"]

    # Ensure there is at least one invoice by generating one (service will return None if nothing to invoice)
    billing_svc = BillingService()
    billing_svc.db = test_mongodb_client

    # Try to generate an invoice for current cycle (best-effort)
    from datetime import datetime

    billing_cycle = datetime.now().strftime("%Y-%m")
    try:
        await billing_svc.generate_invoice(
            user_id, billing_cycle, db=test_mongodb_client
        )
    except Exception:
        # generation may no-op if no usage; continue to call listing endpoint
        pass

    invoices = await get_my_invoices(current_user=user, billing_service=billing_svc)
    # Expect a list-like response
    assert "invoices" in invoices
