import pytest
from unittest.mock import patch, AsyncMock, Mock
from fastapi.testclient import TestClient
from fastapi import status

from app.main import app

@pytest.fixture
def client():
    return TestClient(app)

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

                # Patch virus scanner to pass
                with patch('orchestrator.api.v1.pipeline_orchestrator_api.get_file_virus_scanner') as mock_vs:
                    vs = Mock()
                    vs.scan_file = AsyncMock(return_value={"scanned": True, "infected": False})
                    mock_vs.return_value = vs

                    # Patch subscription service dependency to return not allowed for free tier
                    with patch('orchestrator.api.v1.pipeline_orchestrator_api.get_subscription_service') as mock_sub_dep:
                        sub = Mock()
                        sub.check_and_reserve = AsyncMock(return_value={"allowed": False, "remaining": 0, "tier": "free"})
                        mock_sub_dep.return_value = sub

                        response = client.post(
                            "/process-invoice",
                            files={"file": ("test.pdf", pdf_content, "application/pdf")}
                        )

                        assert response.status_code == status.HTTP_402_PAYMENT_REQUIRED
                        assert "quota" in response.text or "quota" in response.json().get("detail", "")

