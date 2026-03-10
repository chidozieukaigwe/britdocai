import io

import pytest
from fastapi import status
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

pytestmark = pytest.mark.e2e


def _make_multi_page_pdf(pages: int = 3) -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    for p in range(pages):
        c.setFont("Helvetica", 14)
        c.drawString(100, height - 100, f"INVOICE PAGE {p + 1}")
        c.setFont("Helvetica", 11)
        c.drawString(100, height - 140, f"Invoice Number: INV-MID-{p + 1}")
        c.drawString(100, height - 160, "Supplier: Test Supplier Ltd")
        c.drawString(100, height - 180, "Total Amount: £100.00")
        c.showPage()
    c.save()
    buffer.seek(0)
    return buffer.read()


@pytest.mark.asyncio
async def test_pipeline_mid_processing_exhaustion(
    authenticated_async_client,
    test_user_data,
    test_mongodb_client,
    clean_test_environment,
):
    """Simulate mid-processing exhaustion by uploading a multi-page PDF when user's document quota is lower than page count.

    Expectation:
    - With a free-tier subscription that does not cover the page count, the upload should be rejected with 402.
    - After upgrading the subscription (and seeding quota_limits), the same upload should be accepted (200) and return a job_id.
    """
    user_id = test_user_data["user_id"]

    # Ensure clean state
    await test_mongodb_client.subscriptions.delete_many({"user_id": user_id})
    await test_mongodb_client.quota_limits.delete_many({"user_id": user_id})

    # Create subscription with free tier and low document quota (1) so multi-page (3) will exceed
    await test_mongodb_client.subscriptions.insert_one(
        {
            "user_id": user_id,
            "tier": "free",
            "monthly_quota_documents": 1,
            "monthly_api_credits": 1,
        }
    )

    # Generate a 3-page PDF
    pdf_content = _make_multi_page_pdf(pages=3)

    # Upload - expect 402 Payment Required because page_count (3) > quota (1) and free tier
    files = {"file": ("multi_page_invoice.pdf", pdf_content, "application/pdf")}
    response = await authenticated_async_client.post(
        "/api/v1/pipeline/process-invoice", files=files
    )
    assert response.status_code == status.HTTP_402_PAYMENT_REQUIRED

    # Now upgrade to starter tier and seed a generous quota so upload will be allowed
    await test_mongodb_client.subscriptions.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "tier": "starter",
                "monthly_quota_documents": 10,
                "monthly_api_credits": 10,
            }
        },
    )

    # Seed quota_limits record for DOCUMENT_PROCESSING for current billing cycle using subscription helper
    try:
        from business_operations.services.subscription_service import (
            SubscriptionService,
        )

        svc = SubscriptionService()
        billing_cycle = svc._get_current_billing_cycle()
        reset_date = svc._billing_cycle_reset_date(billing_cycle)
        await test_mongodb_client.quota_limits.update_one(
            {
                "user_id": user_id,
                "usage_type": "document_processing",
                "billing_cycle": billing_cycle,
            },
            {
                "$set": {
                    "limit_value": 10,
                    "current_usage": 0,
                    "reset_date": reset_date,
                    "is_hard_limit": True,
                }
            },
            upsert=True,
        )
    except Exception:
        # If seeding fails, continue - the API will reveal actual behavior
        pass

    # Upload again - expect processing to start (200)
    response = await authenticated_async_client.post(
        "/api/v1/pipeline/process-invoice", files=files
    )
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert "job_id" in data
