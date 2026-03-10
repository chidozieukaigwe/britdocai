import asyncio
import time

import pytest

from business_operations.models.usage_models import UsageType
from business_operations.services.subscription_service import \
    SubscriptionService
from business_operations.services.usage_tracking_service import \
    UsageTrackingService

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_subscription_upsert_during_concurrent_reservations(
    monkeypatch, test_mongodb_client
):
    """
    Simulate a subscription upsert (with write delay) occurring concurrently with many
    check_and_reserve calls. Ensure we do not over-allocate beyond the quota limit (5).
    This integration variant uses the real test MongoDB fixture `test_mongodb_client`.
    """
    # Use real MongoDB provided by fixture
    db = test_mongodb_client

    class DbSvc:
        def __init__(self, database):
            self.database = database
            # expose client for compatibility
            self.client = getattr(database, "client", None)

    real_svc = DbSvc(db)

    # Instead of monkeypatching module-level providers, inject the real DB directly
    # into service constructors which accept a DB or db_service parameter.
    # Create service instances that use the real test MongoDB directly.
    usage_svc = UsageTrackingService(db_service=db)
    sub_svc = SubscriptionService(db=db)

    user_id = "race-user"
    usage_type = UsageType.DOCUMENT_PROCESSING

    async def subscription_updater():
        # emulate a subscription creation/update which seeds quota_limits in the real flow
        await sub_svc.update_subscription(
            user_id, tier="starter", monthly_quota=5, monthly_api_credits=100
        )

    async def worker():
        res = await usage_svc.check_and_reserve(user_id, usage_type, 1)
        return res

    # Start subscription updater slightly delayed such that reservation calls may attempt to run while seeding happens
    updater_task = asyncio.create_task(subscription_updater())
    # start many concurrent reservation attempts
    workers = [asyncio.create_task(worker()) for _ in range(10)]

    results = await asyncio.gather(*(workers + [updater_task]))

    # first N results correspond to workers
    worker_results = results[:-1]
    allowed_count = sum(1 for r in worker_results if r.get("allowed"))

    # The quota limit is 5; we should not allow more than 5 successful reservations
    assert (
        allowed_count <= 5
    ), f"Allowed {allowed_count} > limit 5 (possible over-allocation)"

    # also sanity check underlying quota current_usage
    # for the real Mongo fixture, query the test DB directly
    # The quota seeding may be slightly delayed on some environments; retry briefly before failing
    doc = None
    for _ in range(50):
        doc = await db.quota_limits.find_one(
            {
                "user_id": user_id,
                "usage_type": usage_type,
                "billing_cycle": usage_svc._get_current_billing_cycle(),
            }
        )
        if doc is not None:
            break
        await asyncio.sleep(0.02)

    assert (
        doc is not None
    ), "Quota limits document was not created by subscription upsert"
    assert doc["current_usage"] <= 5
