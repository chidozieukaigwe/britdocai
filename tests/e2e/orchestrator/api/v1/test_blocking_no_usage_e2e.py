import asyncio
import io

import pytest
from fastapi import status

from tests.e2e.conftest import sample_pdf_bytes

pytestmark = pytest.mark.e2e


@pytest.mark.asyncio
async def test_blocked_upload_creates_no_usage(
    initialize_infrastructure,
    authenticated_async_client,
    test_user_data,
    test_mongodb_client,
):
    """E2E: upload an over-limit PDF, expect 402, and ensure no document usage was recorded."""
    client = authenticated_async_client
    user = test_user_data
    db = test_mongodb_client

    user_id = user["user_id"]

    # Ensure clean state for usage records
    await db.usage_records.delete_many({"user_id": user_id})

    # Seed subscription as free and set per-document max pages to 2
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

    # Allow a short grace period in case any asynchronous recording attempts occur
    await asyncio.sleep(0.5)

    # Verify no DOCUMENT_PROCESSING usage records exist for this user
    usage_docs = await db.usage_records.find(
        {"user_id": user_id, "usage_type": "document_processing"}
    ).to_list(length=50)
    assert len(usage_docs) == 0
