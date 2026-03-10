import asyncio
from types import SimpleNamespace

import pandas as pd
import pytest

import uk_invoice_processing.services.uk_invoice_processing_service as uk_mod
from ocr_engine.metrics import sentry_metrics
from uk_invoice_processing.services.uk_invoice_processing_service import (
    UKInvoiceProcessingService,
)


@pytest.mark.asyncio
async def test__process_invoice_internal_increments_metric_and_calls_audit(monkeypatch):
    # Enable gating via get_config monkeypatch
    monkeypatch.setattr(
        uk_mod, "get_config", lambda: SimpleNamespace(enable_page_count_gating=True)
    )

    # Prepare service and audit hook
    audit_events = []

    async def audit_hook(event):
        audit_events.append(event)

    svc = UKInvoiceProcessingService(
        enable_hmrc_validation=False,
        enable_mtd_transformation=False,
        enable_address_parsing=False,
    )
    svc.blocked_audit_hook = audit_hook

    # Create 3 page OCR dataframes to exceed free-tier limit (free max = 2)
    ocr_pages = [pd.DataFrame({"text": ["page"]}) for _ in range(3)]

    job_context = {"job_id": "job-1", "user_id": "user-1"}

    # Replace Prometheus metric checks with a sentry_metrics monkeypatch
    calls = []

    def _fake_inc(tier, reason, amount=1):
        calls.append((tier, reason, amount))

    monkeypatch.setattr(sentry_metrics, "inc_feature_gating_block", _fake_inc)
    with pytest.raises(ValueError):
        await svc._process_invoice_internal(
            ocr_dataframes=ocr_pages,
            zone_results=[],
            bio_results=[],
            job_context=job_context,
            original_pdf_path=None,
        )

    # Verify the wrapper was called once
    assert len(calls) == 1
    assert calls[0][0] == "free"
    assert calls[0][1] == "page_count_exceeds_tier_limit"

    # Audit hook should have been called once with expected keys
    assert len(audit_events) == 1
    evt = audit_events[0]
    assert evt["job_id"] == "job-1"
    assert evt["user_id"] == "user-1"
    assert evt["tier"] == "free"
    assert evt["reason"] == "page_count_exceeds_tier_limit"


@pytest.mark.asyncio
async def test_process_uk_invoice_central_gate_records_audit_and_metric(monkeypatch):
    monkeypatch.setattr(
        uk_mod, "get_config", lambda: SimpleNamespace(enable_page_count_gating=True)
    )

    audit_events = []

    async def audit_hook(event):
        audit_events.append(event)

    svc = UKInvoiceProcessingService(
        enable_hmrc_validation=False,
        enable_mtd_transformation=False,
        enable_address_parsing=False,
    )
    svc.blocked_audit_hook = audit_hook

    # Create 3 page OCR dataframes to exceed free-tier limit
    ocr_pages = [pd.DataFrame({"text": ["p"]}) for _ in range(3)]
    job_context = {"job_id": "job-2", "user_id": "user-2"}

    calls = []

    def _fake_inc2(tier, reason, amount=1):
        calls.append((tier, reason, amount))

    monkeypatch.setattr(sentry_metrics, "inc_feature_gating_block", _fake_inc2)

    result = await svc.process_uk_invoice(
        ocr_dataframes=ocr_pages,
        zone_results=[],
        bio_results=[],
        job_context=job_context,
        original_pdf_path=None,
    )

    # Verify the wrapper was called once during processing
    assert isinstance(result, dict)
    assert result.get("status") == "error"
    assert len(calls) == 1
    assert len(audit_events) == 1
    evt = audit_events[0]
    assert evt["job_id"] == "job-2"
    assert evt["user_id"] == "user-2"
    assert evt["tier"] == "free"
