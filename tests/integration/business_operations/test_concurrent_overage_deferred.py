import asyncio
from datetime import datetime

import pytest

from business_operations.models.usage_models import UsageType
from business_operations.services.subscription_service import \
    SubscriptionService

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_concurrent_record_overage_deferred(test_mongodb_client, monkeypatch):
    """Simulate many concurrent calls to `record_overage` and assert that
    overage records and subscription pending amounts are accumulated correctly
    (deferred invoicing - no immediate invoice should be created).
    """
    db = test_mongodb_client
    user_id = "race-user-overage"

    # seed a subscription with zero pending overage
    await db.subscriptions.insert_one(
        {
            "user_id": user_id,
            "tier": "paid",
            "monthly_quota_documents": 100,
            "pending_overage_amount": 0.0,
            "pending_overage_units": 0.0,
        }
    )

    # Provide a simple DB service wrapper for dependency injection
    class DbSvc:
        def __init__(self, database):
            self.database = database
            self.client = getattr(database, "client", None)

    real_svc = DbSvc(db)
    monkeypatch.setattr(
        "ocr_engine.config.dependencies.get_database_service", lambda: real_svc
    )

    svc = SubscriptionService()

    billing_cycle = datetime.utcnow().strftime("%Y-%m")

    async def record_one(i):
        await svc.record_overage(
            user_id,
            billing_cycle,
            units=1.0,
            amount=1.5,
            usage_type=UsageType.DOCUMENT_PROCESSING,
        )

    # Run 10 concurrent overage recordings
    tasks = [asyncio.create_task(record_one(i)) for i in range(10)]
    await asyncio.gather(*tasks)

    # Verify overage records were created
    overage_count = await db.overage_records.count_documents(
        {"user_id": user_id, "billing_cycle": billing_cycle}
    )
    assert overage_count == 10

    # Verify subscription pending amount/units accumulated
    sub = await db.subscriptions.find_one({"user_id": user_id})
    assert sub is not None
    assert sub.get("pending_overage_units", 0) == pytest.approx(10.0)
    assert sub.get("pending_overage_amount", 0.0) == pytest.approx(10 * 1.5)

    # Ensure no immediate invoices were created (deferred behavior)
    invoice_count = await db.billing_invoices.count_documents({"user_id": user_id})
    assert invoice_count == 0
