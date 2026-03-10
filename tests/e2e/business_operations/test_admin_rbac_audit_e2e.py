import os

import pytest
from fastapi import status

pytestmark = pytest.mark.e2e


@pytest.mark.asyncio
async def test_admin_rbac_forbidden_without_token(
    initialize_infrastructure, authenticated_async_client
):
    """Requests to internal admin endpoint without X-INTERNAL-TOKEN should be forbidden for non-admin users."""
    client = authenticated_async_client

    resp = await client.post(
        "/api/v1/business/internal/subscription/metadata/max-pages",
        json={"user_id": "e2e-rbac-user", "max_pages_per_document": 5},
    )

    assert resp.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.asyncio
async def test_admin_audit_recorded_on_success(
    initialize_infrastructure, authenticated_async_client, test_mongodb_client
):
    """When called with a valid internal token, admin endpoint should succeed and write an audit record."""
    client = authenticated_async_client
    db = test_mongodb_client

    from ocr_engine.utils.secrets import read_secret

    token = read_secret("internal_api_token") or __import__("os").getenv(
        "INTERNAL_API_TOKEN", "test_internal_api_token"
    )

    # clean possible prior audit docs
    await db.billing_audit.delete_many({})

    resp = await client.post(
        "/api/v1/business/internal/subscription/metadata/max-pages",
        json={"user_id": "e2e-rbac-user", "max_pages_per_document": 7},
        headers={"X-INTERNAL-TOKEN": token},
    )

    assert resp.status_code == status.HTTP_200_OK

    # verify an audit entry was written
    audit = await db.billing_audit.find_one(
        {"action": "admin_set_max_pages", "target_user_id": "e2e-rbac-user"}
    )
    assert audit is not None
