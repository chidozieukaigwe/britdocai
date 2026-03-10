import asyncio

import pytest

from business_operations.services.usage_tracking_service import \
    UsageTrackingService

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_concurrent_reservations_with_subscription_upsert(
    test_mongodb_client, monkeypatch
):
    """Simulate concurrent reservations and an in-flight subscription upsert using a
    fake DB that supports sessions. The intention is to assert that atomic
    behavior prevents over-allocation under realistic timing conditions.
    """
    db = test_mongodb_client
    user_id = "race-user"

    # seed a subscription with low quota in real test DB
    await db.subscriptions.insert_one(
        {"user_id": user_id, "monthly_quota_documents": 5}
    )

    # Provide a simple service wrapper expected by code under test
    class DbSvc:
        def __init__(self, database):
            self.database = database
            self.client = getattr(database, "client", None)

    real_svc = DbSvc(db)
    monkeypatch.setattr(
        "ocr_engine.config.dependencies.get_database_service", lambda: real_svc
    )

    svc = UsageTrackingService()

    async def reserve_one(i):
        return await svc.check_and_reserve(user_id, 1, usage_type="document")

    # Run 10 concurrent reservation attempts while the subscription upsert runs
    async def upsert_subscription():
        # Simulate a delay before committing a new higher quota
        await asyncio.sleep(0.05)
        await db.subscriptions.update_one(
            {"user_id": user_id}, {"$set": {"monthly_quota_documents": 5}}
        )

    tasks = [asyncio.create_task(reserve_one(i)) for i in range(10)]
    tasks.append(asyncio.create_task(upsert_subscription()))

    results = await asyncio.gather(*tasks)

    allowed_count = sum(1 for r in results if getattr(r, "allowed", False) or r is True)
    assert allowed_count <= 5
