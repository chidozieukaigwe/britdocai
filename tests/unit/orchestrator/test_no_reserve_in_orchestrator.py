import asyncio
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from orchestrator.pipeline_orchestrator import PipelineOrchestrator


@pytest.mark.asyncio
async def test_orchestrator_does_not_call_check_and_reserve(monkeypatch):
    # Arrange: create a PipelineOrchestrator instance without running expensive __init__
    orchestrator = PipelineOrchestrator.__new__(PipelineOrchestrator)

    # Provide a minimal job_manager with async create_job
    async def fake_create_job(user_id, filename=None):
        return "job_no_reserve"

    orchestrator.job_manager = SimpleNamespace(create_job=fake_create_job)

    # Prevent background processing from running by stubbing out create_task
    monkeypatch.setattr(asyncio, "create_task", lambda coro: None)

    # Patch SubscriptionService.check_and_reserve so we can assert it wasn't awaited
    from business_operations.services.subscription_service import \
        SubscriptionService

    mock_check = AsyncMock()
    monkeypatch.setattr(SubscriptionService, "check_and_reserve", mock_check)

    # Act: call process_invoice (should not call SubscriptionService.check_and_reserve)
    job_id = await orchestrator.process_invoice(
        pdf_file_path="/tmp/fake.pdf",
        user_id="test_user",
        original_filename="f.pdf",
        uk_invoice_service=None,
        page_count=1,
    )

    # Assert: job id returned and check_and_reserve not awaited
    assert job_id == "job_no_reserve"
    mock_check.assert_not_awaited()
