import asyncio
import io
import os

import pytest
from fastapi import status

pytestmark = pytest.mark.e2e


@pytest.mark.asyncio
async def test_admin_set_max_pages_e2e(
    initialize_infrastructure, authenticated_async_client, test_mongodb_client
):
    """E2E: call internal admin endpoint with X-INTERNAL-TOKEN and verify subscription metadata is set in DB."""
    client = authenticated_async_client
    db = test_mongodb_client

    # Use the internal test token configured in docker compose
    from ocr_engine.utils.secrets import read_secret

    token = read_secret("internal_api_token") or __import__("os").getenv(
        "INTERNAL_API_TOKEN", "test_internal_api_token"
    )

    # Ensure no subscription exists first
    await db.subscriptions.delete_many({})

    resp = await client.post(
        "/api/v1/business/internal/subscription/metadata/max-pages",
        json={"user_id": "e2e-user-1", "max_pages_per_document": 3},
        headers={"X-INTERNAL-TOKEN": token},
    )

    assert resp.status_code == status.HTTP_200_OK

    # Verify DB persisted metadata
    sub = await db.subscriptions.find_one({"user_id": "e2e-user-1"})
    assert sub is not None
    metadata = sub.get("metadata", {})
    assert metadata.get("max_pages_per_document") == 3
