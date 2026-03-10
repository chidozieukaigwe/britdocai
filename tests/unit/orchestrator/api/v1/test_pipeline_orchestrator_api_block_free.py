from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastapi import status
from fastapi.testclient import TestClient

# Avoid importing `app` at module import time to allow tests to patch infrastructure dependencies first
# `app` will be imported inside the fixture after we patch get_database_service


@pytest.fixture
def client():
    # Provide a fake database service for app startup and handlers
    class _FakeCollection:
        async def find_one(self, *args, **kwargs):
            return None

        async def insert_one(self, *args, **kwargs):
            class R:
                pass

            return R()

        async def update_one(self, *args, **kwargs):
            class R:
                matched_count = 0

            return R()

        async def aggregate(self, *args, **kwargs):
            class Cursor:
                async def to_list(self, length=None):
                    return []

            return Cursor()

    class _FakeDB:
        def __init__(self):
            self.documents = _FakeCollection()
            self.ocr_results = _FakeCollection()
            self.users = _FakeCollection()
            self.audit_logs = _FakeCollection()
            self.pdf_jobs = _FakeCollection()
            self.ocr_cleaning_jobs = _FakeCollection()
            self.refresh_tokens = _FakeCollection()
            self.email_verification_tokens = _FakeCollection()
            self.password_reset_tokens = _FakeCollection()
            self.token_blacklist = _FakeCollection()
            self.usage_records = _FakeCollection()
            self.quota_limits = _FakeCollection()
            self.billing_invoices = _FakeCollection()
            self.zone_configs = _FakeCollection()
            self.pipeline_orchestration_jobs = _FakeCollection()
            self.pipeline_orchestration_job_artifacts = _FakeCollection()
            self.tagging_configs = _FakeCollection()
            self.review_manager = _FakeCollection()
            self.document_registry = _FakeCollection()
            self.training_data_batches = _FakeCollection()
            self.gdpr_audit_logs = _FakeCollection()

    fake_db_service = Mock()
    fake_db_service.database = _FakeDB()

    patcher = patch(
        "ocr_engine.config.dependencies.get_database_service",
        return_value=fake_db_service,
    )
    started = patcher.start()
    from app.main import app  # Import app here, after patching

    client = TestClient(app)
    yield client
    patcher.stop()


@pytest.mark.unit
def test_process_invoice_blocks_free_tier(client):
    # Prepare a minimal PDF payload
    pdf_content = b"%PDF-1.4\n1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n"

    # Create fake current user
    from user_management.models.permissions import Permission

    fake_user = Mock()
    fake_user.id = "user_free"
    # Use Permission enum values so PermissionChecker comparisons succeed
    fake_user.permissions = [Permission.DOCUMENT_UPLOAD, Permission.DOCUMENT_PROCESS]
    fake_user.email = "test@example.com"
    fake_user.role = Mock()
    fake_user.role.value = "END_USER"

    # Mocks for dependencies used inside handler
    sub = Mock()
    sub.check_and_reserve = AsyncMock(
        return_value={"allowed": False, "remaining": 0, "tier": "free"}
    )
    # Provide an awaitable get_subscription to match application usage (returns None by default)
    sub.get_subscription = AsyncMock(return_value=None)

    # Use a lightweight coroutine-based orchestrator so `await orchestrator.process_invoice(...)` works
    class DummyOrchestrator:
        async def process_invoice(
            self, pdf_file_path, user_id, original_filename=None, **kwargs
        ):
            return "job123"

        async def cleanup_job_file(self, path, job_id):
            return None

    orchestrator = DummyOrchestrator()

    # BackgroundTasks mock
    bg = Mock()
    bg.add_task = Mock()

    # Prepare a dummy upload file with file-like object supporting seek/tell
    import io
    import tempfile
    import uuid
    from pathlib import Path

    class DummyUpload:
        def __init__(self, content, filename):
            self.filename = filename
            self.file = io.BytesIO(content)

        async def read(self):
            self.file.seek(0)
            return self.file.read()

    upload = DummyUpload(pdf_content, "test.pdf")

    # Patch FilePathSanitizer and virus scanner used in module
    with patch(
        "orchestrator.api.v1.pipeline_orchestrator_api.FilePathSanitizer.sanitize_filename",
        return_value="test.pdf",
    ):
        with patch(
            "orchestrator.api.v1.pipeline_orchestrator_api.FilePathSanitizer.create_secure_temp_path"
        ) as mock_temp_path:
            # Create a temporary path for the upload
            tmp = Path(tempfile.gettempdir()) / f"test_upload_{uuid.uuid4().hex}.pdf"
            mock_temp_path.return_value = tmp

            with patch(
                "orchestrator.api.v1.pipeline_orchestrator_api.virus_scanner"
            ) as mock_vs:
                # Ensure virus_scanner.scan_file is awaitable
                mock_vs.scan_file = AsyncMock(
                    return_value={"scanned": True, "infected": False}
                )

                # Stub PDF page counting to avoid PyPDF2 parsing of minimal test bytes
                with patch(
                    "orchestrator.api.v1.pipeline_orchestrator_api.count_pdf_pages",
                    return_value=1,
                ):
                    # Now call the handler directly (avoid TestClient to prevent other middleware DB calls)
                    import asyncio

                    from fastapi import HTTPException

                    from orchestrator.api.v1.pipeline_orchestrator_api import (
                        process_invoice,
                    )

                    async def run():
                        try:
                            return await process_invoice(
                                bg,
                                upload,
                                current_user=fake_user,
                                orchestrator=orchestrator,
                                subscription_service=sub,
                            )
                        except HTTPException as e:
                            raise e

                    with pytest.raises(HTTPException) as exc:
                        asyncio.get_event_loop().run_until_complete(run())

                    assert exc.value.status_code == status.HTTP_402_PAYMENT_REQUIRED
