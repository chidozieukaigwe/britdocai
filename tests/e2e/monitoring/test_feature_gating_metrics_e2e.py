import asyncio
import io
import time
from pathlib import Path

import pytest
from fastapi import status

from tests.e2e.conftest import sample_pdf_bytes

pytestmark = pytest.mark.e2e


@pytest.mark.asyncio
async def test_feature_gating_increments_metrics(
    initialize_infrastructure,
    authenticated_async_client,
    test_user_data,
    test_mongodb_client,
):
    """E2E: upload a PDF that exceeds subscription max pages, expect 402, then check /metrics increments."""
    client = authenticated_async_client
    user = test_user_data

    # Replace Prometheus polling with an in-process sentry_metrics mock
    from ocr_engine.metrics import sentry_metrics

    calls = []

    def _fake_inc(tier, reason, amount=1):
        calls.append((tier, reason, amount))

    # patch the wrapper
    sentry_metrics.inc_feature_gating_block = _fake_inc

    # Ensure subscription metadata override exists (set to 2 pages)
    db = test_mongodb_client
    user_id = user["user_id"]
    await db.subscriptions.update_one(
        {"user_id": user_id},
        {"$set": {"user_id": user_id, "tier": "free"}},
        upsert=True,
    )
    await db.subscriptions.update_one(
        {"user_id": user_id}, {"$set": {"metadata.max_pages_per_document": "2"}}
    )

    # Create a 3-page PDF that will exceed the max_pages override
    pdf_bytes = sample_pdf_bytes(pages=3)

    files = {"file": ("test.pdf", io.BytesIO(pdf_bytes), "application/pdf")}

    upload_resp = await client.post("/api/v1/pipeline/process-invoice", files=files)

    assert upload_resp.status_code == status.HTTP_402_PAYMENT_REQUIRED

    # Wait up to 5s for the wrapper to be called
    deadline = time.time() + 5
    while time.time() < deadline:
        if any(tier == "free" and reason == "page_count_exceeds_tier_limit" for tier, reason, _ in calls):
            break
        await asyncio.sleep(0.2)

    assert any(tier == "free" and reason == "page_count_exceeds_tier_limit" for tier, reason, _ in calls)
