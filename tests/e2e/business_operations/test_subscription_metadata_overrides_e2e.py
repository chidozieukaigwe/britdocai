import asyncio
import io
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e


@pytest.mark.asyncio
async def test_subscription_metadata_override_e2e(
    initialize_infrastructure,
    authenticated_async_client,
    test_user_data,
    test_mongodb_client,
):
    """E2E test: create a subscription with metadata override and verify the API enforces it.

    Workflow:
    - Ensure infrastructure is initialized
    - Create/update subscription for test user with metadata `max_pages_per_document` = 2
    - Upload a 3-page PDF and expect a 402 Payment Required due to page limit
    """
    client = authenticated_async_client
    user_id = test_user_data["user_id"]
    # 1) Set subscription metadata via the public subscribe API (service will persist it)
    # Note: /api/v1/business/subscribe accepts tier but not metadata; we use the internal admin update
    # For E2E we will call the admin internal endpoint to set metadata directly in DB.

    # Direct DB update: use the test_mongodb_client fixture to update the subscription document
    db = test_mongodb_client
    # Ensure subscription exists for the user
    await db.subscriptions.update_one(
        {"user_id": user_id},
        {"$set": {"user_id": user_id, "tier": "free", "monthly_quota_documents": 100}},
        upsert=True,
    )
    # Apply metadata override
    await db.subscriptions.update_one(
        {"user_id": user_id}, {"$set": {"metadata.max_pages_per_document": "2"}}
    )

    # 2) Create a simple 3-page PDF in memory
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for i in range(3):
        c.drawString(100, 750, f"Page {i+1}")
        c.showPage()
    c.save()
    buf.seek(0)

    files = {"file": ("three_page.pdf", buf.read(), "application/pdf")}

    # 3) POST to process-invoice endpoint and expect a 402 due to page limit override
    resp = await client.post("/api/v1/pipeline/process-invoice", files=files)
    assert resp.status_code == 402
    data = resp.json()
    assert "Upgrade" in data.get("detail", "") or "allows max" in data.get("detail", "")
