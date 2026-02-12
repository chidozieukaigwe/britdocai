import pytest
from unittest.mock import patch, AsyncMock, Mock
from fastapi.testclient import TestClient
from fastapi import status

# Avoid importing `app` at module import time to allow tests to patch infrastructure dependencies first
# `app` will be imported inside the fixture after we patch get_database_service

@pytest.fixture
def client():
    # Provide a fake database service for app startup and handlers
    class _FakeCollection:
        async def find_one(self, *args, **kwargs):
            return None
        async def insert_one(self, *args, **kwargs):
            class R: pass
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

    patcher = patch('ocr_engine.config.dependencies.get_database_service', return_value=fake_db_service)
    started = patcher.start()
    from app.main import app  # Import app here, after patching
    client = TestClient(app)
    yield client
    patcher.stop()

@pytest.mark.unit
def test_process_invoice_blocks_free_tier(client):
    # Prepare a minimal PDF payload
    pdf_content = b"%PDF-1.4\n1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n"

    # Patch get_current_active_user dependency to provide a fake user
    fake_user = Mock()
    fake_user.id = "user_free"
    fake_user.permissions = ["DOCUMENT_UPLOAD", "DOCUMENT_PROCESS"]
    fake_user.email = "test@example.com"
    fake_user.role = Mock()
    fake_user.role.value = "END_USER"

    with patch('orchestrator.api.v1.pipeline_orchestrator_api.get_current_active_user', return_value=fake_user):
        # Patch FilePathSanitizer to avoid filesystem writes
        with patch('orchestrator.api.v1.pipeline_orchestrator_api.FilePathSanitizer.sanitize_filename', return_value='test.pdf'):
            with patch('orchestrator.api.v1.pipeline_orchestrator_api.FilePathSanitizer.create_secure_temp_path') as mock_temp_path:
                temp_mock = Mock()
                temp_mock.write_bytes = Mock()
                temp_mock.unlink = Mock()
                mock_temp_path.return_value = temp_mock

                # Patch virus scanner at module level (subscription service imported late)
                with patch('orchestrator.api.v1.pipeline_orchestrator_api.virus_scanner') as mock_vs:
                    vs = Mock()
                    vs.scan_file = AsyncMock(return_value={"scanned": True, "infected": False})
                    mock_vs.return_value = vs

                    # Patch subscription service dependency to return not allowed for free tier
                    with patch('orchestrator.api.v1.pipeline_orchestrator_api.get_subscription_service') as mock_sub_dep:
                        sub = Mock()
                        sub.check_and_reserve = AsyncMock(return_value={"allowed": False, "remaining": 0, "tier": "free"})
                        mock_sub_dep.return_value = sub

                        response = client.post(
                            "/api/v1/pipeline/process-invoice",
                            files={"file": ("test.pdf", pdf_content, "application/pdf")}
                        )

                        assert response.status_code == status.HTTP_402_PAYMENT_REQUIRED
                        assert "quota" in response.text or "quota" in response.json().get("detail", "")
