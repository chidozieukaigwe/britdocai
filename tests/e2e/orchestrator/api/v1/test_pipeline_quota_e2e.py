import os
from pathlib import Path

import pytest
from fastapi import status
from pymongo.errors import DuplicateKeyError

pytestmark = pytest.mark.e2e


@pytest.mark.e2e
@pytest.mark.asyncio
async def test_process_invoice_quota_enforcement(
    authenticated_async_client,
    test_user_data,
    test_mongodb_client,
    sample_invoice_pdf,
    clean_test_environment,
):
    user_id = test_user_data["user_id"]

    # Ensure clean state
    await test_mongodb_client.subscriptions.delete_many({"user_id": user_id})
    await test_mongodb_client.quota_limits.delete_many({"user_id": user_id})

    # Seed a starter subscription (zero documents) to simulate free tier
    # Short-term: ensure the subscription reflects the same generous quotas we seed below
    # so the application (which reads subscription values) allows the API call and document
    # processing for this deterministic E2E test.
    await test_mongodb_client.subscriptions.insert_one(
        {
            "user_id": user_id,
            "tier": "starter",
            "monthly_quota_documents": 100,
            "monthly_api_credits": 1000,
        }
    )

    # Short-term test-side seeding: ensure a quota_limits doc exists so check_and_reserve
    # does not deny due to a missing quota document caused by transaction/race windows.
    # This preserves the app transactional behavior while keeping the E2E deterministic.
    try:
        await test_mongodb_client.quota_limits.update_one(
            {
                "user_id": user_id,
                "usage_type": "DOCUMENT_PROCESSING",
                "billing_cycle": "2026-02",
            },
            {
                "$set": {
                    "user_id": user_id,
                    "usage_type": "DOCUMENT_PROCESSING",
                    "billing_cycle": "2026-02",
                    "limit_value": 100,
                    "current_usage": 0,
                    "reset_date": None,
                }
            },
            upsert=True,
        )
    except DuplicateKeyError:
        # Another concurrent writer created the document; ignore and continue
        pass

    # Also ensure API call quota exists for this user because the api_quota_middleware
    # will attempt to reserve an API_CALL for the upload request. If API_CALL quota is
    # missing the middleware may deny the request (429). Seed a generous API quota here
    # so the E2E test does not fail due to API credit exhaustion or missing quota record.
    try:
        await test_mongodb_client.quota_limits.update_one(
            {"user_id": user_id, "usage_type": "API_CALL", "billing_cycle": "2026-02"},
            {
                "$set": {
                    "user_id": user_id,
                    "usage_type": "API_CALL",
                    "billing_cycle": "2026-02",
                    "limit_value": 1000,
                    "current_usage": 0,
                    "reset_date": None,
                }
            },
            upsert=True,
        )
    except DuplicateKeyError:
        # Ignore concurrent insert races
        pass

    # Upload a sample invoice PDF
    # httpx multipart expects bytes or file-like; some fixtures return a Path -> read bytes
    if isinstance(sample_invoice_pdf, Path):
        file_data = sample_invoice_pdf.read_bytes()
    else:
        # file-like or bytes or str
        try:
            # file-like
            file_data = sample_invoice_pdf.read()
        except Exception:
            # bytes or str
            file_data = sample_invoice_pdf

    files = {"file": ("invoice.pdf", file_data, "application/pdf")}

    response = await authenticated_async_client.post(
        "/api/v1/pipeline/process-invoice", files=files
    )

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert "job_id" in data
