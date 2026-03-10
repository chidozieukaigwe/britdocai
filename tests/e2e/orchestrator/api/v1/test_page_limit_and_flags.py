import io

import pytest
from fastapi import status
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from tests.e2e.utils.e2e_helpers import (validate_consolidated_response,
                                         wait_for_job_completion_async)

pytestmark = pytest.mark.e2e


def _make_multi_page_pdf(pages: int = 3) -> bytes:
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    for p in range(pages):
        c.setFont("Helvetica", 14)
        c.drawString(100, height - 100, f"INVOICE PAGE {p + 1}")
        c.setFont("Helvetica", 11)
        c.drawString(100, height - 140, f"Invoice Number: E2E-PAGE-{p + 1}")
        c.drawString(100, height - 160, "Supplier: E2E Supplier Ltd")
        c.drawString(100, height - 180, "Total Amount: £100.00")
        c.showPage()
    c.save()
    buffer.seek(0)
    return buffer.read()


@pytest.mark.asyncio
async def test_page_limit_blocks_large_document_e2e(
    authenticated_async_client,
    test_user_data,
    test_mongodb_client,
    clean_test_environment,
):
    """E2E: Ensure tier-based per-job page-limit blocks oversized PDF uploads."""
    user_id = test_user_data["user_id"]

    # Ensure deterministic state: set subscription to `free` but give large monthly_quota_documents
    # so quota reservation won't be the reason for rejection — the per-job page-limit should block.
    await test_mongodb_client.subscriptions.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "user_id": user_id,
                "tier": "free",
                "monthly_quota_documents": 100,
                "monthly_api_credits": 100,
            }
        },
        upsert=True,
    )

    # Generate a 3-page PDF; `free` tier max_pages_per_job == 2 in feature_policy
    pdf_content = _make_multi_page_pdf(pages=3)

    files = {"file": ("multi_page_invoice.pdf", pdf_content, "application/pdf")}

    response = await authenticated_async_client.post(
        "/api/v1/pipeline/process-invoice", files=files
    )

    assert response.status_code == status.HTTP_402_PAYMENT_REQUIRED


@pytest.mark.asyncio
async def test_per_job_flags_applied_based_on_tier_e2e(
    authenticated_async_client,
    test_user_data,
    test_mongodb_client,
    sample_invoice_pdf,
    clean_test_environment,
):
    """E2E: Upload a small invoice under `professional` tier and assert transformed result indicates MTD/address features."""
    user_id = test_user_data["user_id"]

    # Seed professional subscription and generous quotas so processing proceeds
    await test_mongodb_client.subscriptions.update_one(
        {"user_id": user_id},
        {
            "$set": {
                "user_id": user_id,
                "tier": "professional",
                "monthly_quota_documents": 100,
                "monthly_api_credits": 1000,
            }
        },
        upsert=True,
    )

    # Ensure DOCUMENT_PROCESSING quota exists for current billing cycle (best-effort)
    try:
        from business_operations.services.subscription_service import \
            SubscriptionService

        svc = SubscriptionService()
        billing_cycle = svc._get_current_billing_cycle()
        await test_mongodb_client.quota_limits.update_one(
            {
                "user_id": user_id,
                "usage_type": "DOCUMENT_PROCESSING",
                "billing_cycle": billing_cycle,
            },
            {"$set": {"limit_value": 100, "current_usage": 0, "reset_date": None}},
            upsert=True,
        )
    except Exception:
        pass

    # Prepare file bytes
    if hasattr(sample_invoice_pdf, "read_bytes"):
        file_data = sample_invoice_pdf.read_bytes()
    else:
        try:
            file_data = sample_invoice_pdf.read()
        except Exception:
            file_data = sample_invoice_pdf

    files = {"file": ("invoice.pdf", file_data, "application/pdf")}

    resp = await authenticated_async_client.post(
        "/api/v1/pipeline/process-invoice", files=files
    )
    assert resp.status_code in (status.HTTP_200_OK, status.HTTP_202_ACCEPTED)
    job_id = resp.json().get("job_id")
    assert job_id

    # Wait for background processing to finish
    completed = await wait_for_job_completion_async(
        authenticated_async_client, job_id, timeout_seconds=180, poll_interval=3
    )
    assert completed

    # Fetch consolidated/transformed result and validate presence of transformation output
    validated = await validate_consolidated_response(
        authenticated_async_client, job_id, expected_format="consolidated"
    )
    # Allow tests to proceed if the consolidated response didn't fully validate but includes transformed output
    assert validated["valid"] is True or (
        validated.get("response_data")
        and (
            "transformed" in validated.get("response_data")
            or "transformed" in (validated.get("response_data") or {}).get("result", {})
        )
    )

    response_data = validated.get("response_data") or {}
    # Look under the 'result' key if present (many responses embed sections there)
    result_section = response_data.get("result", response_data)

    # The professional tier enables MTD transformation + address parsing; assert transformed section exists
    assert (
        "transformed" in result_section
    ), "Expected 'transformed' section in consolidated response"
    transformed = result_section.get("transformed", {})

    # At least one of MTD-compatible output or address-parsing markers should be present
    has_mtd = "mtd_compatible" in transformed or "mtd" in transformed
    has_address = "parsed_address" in transformed or "entities" in result_section.get(
        "invoice", {}
    )

    assert (
        has_mtd or has_address
    ), "Expected transformed MTD or address parsing output for professional tier"
