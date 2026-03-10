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

    # Ensure metrics are enabled in this test environment
    resp = await client.get("/metrics")
    assert resp.status_code == 200

    # Read initial metric value (may be 0) and log payload for debugging
    metrics_text = resp.text
    print("--- METRICS BEFORE UPLOAD ---")
    print(metrics_text)
    print("--- END METRICS BEFORE UPLOAD ---")
    before = 0.0
    for line in metrics_text.splitlines():
        if (
            line.startswith("feature_gating_block_total")
            and 'tier="free"' in line
            and 'reason="page_count_exceeds_tier_limit"' in line
        ):
            try:
                before = float(line.split()[-1])
            except Exception:
                before = 0.0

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

    # Poll /metrics for up to 5s for the counter to increase
    deadline = time.time() + 5
    after = None
    while time.time() < deadline:
        resp = await client.get("/metrics")
        if resp.status_code != 200:
            await asyncio.sleep(0.2)
            continue
        metrics_text = resp.text
        print("--- METRICS POLL ---")
        print(metrics_text)
        print("--- END METRICS POLL ---")
        for line in metrics_text.splitlines():
            if (
                line.startswith("feature_gating_block_total")
                and 'tier="free"' in line
                and 'reason="page_count_exceeds_tier_limit"' in line
            ):
                try:
                    after = float(line.split()[-1])
                except Exception:
                    after = None
        if after is not None and after >= before + 1.0:
            break
        await asyncio.sleep(0.2)

    assert after is not None and after >= before + 1.0
