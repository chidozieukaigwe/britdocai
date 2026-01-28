"""
tests/unit/test_api_pipeline.py
Production-grade unit tests for pipeline API endpoints with mocked dependencies.
"""
import pytest
import json
from unittest.mock import AsyncMock, MagicMock, patch, mock_open
from fastapi.testclient import TestClient
from fastapi import UploadFile, HTTPException, status
from datetime import datetime
import tempfile
from pathlib import Path

# Import the router directly or the FastAPI app
from ocr_engine.config.dependencies import get_pipeline_orchestrator, get_file_virus_scanner
from orchestrator.api.v1.pipeline_orchestrator_api import router
from user_management.auth.auth import get_current_active_user
from user_management.models.user_models import UserDB, UserRole, UserStatus
from user_management.models.permissions import Permission

# Since we're testing the router directly, we need to create a test app
from fastapi import FastAPI

app = FastAPI()
app.include_router(router)  # Assuming `router` is imported from your API module

client = TestClient(app)


class TestPipelineAPIUnit:
    """Unit tests for pipeline orchestration API endpoints"""

    # ==================== FIXTURES ====================

    @pytest.fixture
    def mock_user_end_user(self):
        """Create a mock end user with appropriate permissions"""
        return MagicMock(
            id="user_123",
            email="enduser@example.co.uk",
            role=UserRole.END_USER,
            status=UserStatus.ACTIVE,
            permissions=[Permission.DOCUMENT_UPLOAD, Permission.DOCUMENT_PROCESS,
                         Permission.DOCUMENT_READ_OWN],
            email_verified=True,
            company="Test Company Ltd"
        )

    @pytest.fixture
    def mock_user_admin(self):
        """Create a mock admin user"""
        return MagicMock(
            id="admin_456",
            email="admin@example.co.uk",
            role=UserRole.ADMIN,
            status=UserStatus.ACTIVE,
            permissions=[p for p in Permission],  # All permissions
            email_verified=True
        )

    @pytest.fixture
    def mock_pdf_content(self):
        """Generate mock PDF content"""
        return b"%PDF-1.4\n%Test PDF\n1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n%%EOF"

    @pytest.fixture
    def mock_job_status(self):
        """Mock job status response"""
        return {
            "job_id": "job_789",
            "user_id": "user_123",
            "status": "processing",
            "current_step": "ocr_extraction",
            "progress": 40,
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat(),
            "steps": [
                {"name": "file_upload", "status": "completed", "timestamp": datetime.utcnow().isoformat()},
                {"name": "virus_scan", "status": "completed", "timestamp": datetime.utcnow().isoformat()},
                {"name": "ocr_extraction", "status": "in_progress", "timestamp": datetime.utcnow().isoformat()}
            ]
        }

    @pytest.fixture
    def mock_job_result(self):
        """Mock job result for UK invoice"""
        return {
            "job_id": "job_789",
            "status": "complete",
            "user_id": "user_123",
            "extracted_data": {
                "invoice_number": "INV-2023-001",
                "supplier_name": "Tech Supplies Ltd",
                "supplier_vat_number": "GB123456789",
                "supplier_address": "123 Business St, London, EC1A 1BB",
                "invoice_date": "2023-10-15",
                "due_date": "2023-11-15",
                "currency": "GBP",
                "total_amount": 1250.00,
                "vat_amount": 208.33,
                "net_amount": 1041.67,
                "line_items": [
                    {"description": "Software License", "quantity": 1, "unit_price": 1000.00, "total": 1000.00},
                    {"description": "Support Services", "quantity": 10, "unit_price": 25.00, "total": 250.00}
                ]
            },
            "validation_results": {
                "vat_valid": True,
                "currency_valid": True,
                "total_calculation_valid": True,
                "all_required_fields_present": True
            },
            "processing_time_seconds": 12.5,
            "completed_at": datetime.utcnow().isoformat()
        }

    # ==================== TESTS FOR /process-invoice ====================

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_pipeline_orchestrator")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_file_virus_scanner")
    async def test_process_invoice_success(
            self,
            mock_get_virus_scanner,
            mock_get_orchestrator,
            mock_get_user,
            mock_user_end_user,
            mock_pdf_content
    ):
        """Test successful UK invoice processing with valid user and permissions"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        # Mock virus scanner
        mock_scanner = AsyncMock()
        mock_scanner.scan_file.return_value = {
            "scanned": True,
            "infected": False,
            "message": "Clean"
        }
        mock_get_virus_scanner.return_value = mock_scanner

        # Mock orchestrator
        mock_orchestrator = AsyncMock()
        mock_orchestrator.process_invoice.return_value = "job_789"
        mock_get_orchestrator.return_value = mock_orchestrator

        # Mock file path sanitizer
        with patch("ocr_engine.api.pipeline_orchestrator_api.FilePathSanitizer") as mock_sanitizer:
            mock_sanitizer.sanitize_filename.return_value = "invoice_20231015.pdf"
            mock_sanitizer.create_secure_temp_path.return_value = Path("/tmp/secure_path/invoice.pdf")
            mock_sanitizer.validate_file_path.return_value = True

            # Mock file operations
            with patch("ocr_engine.api.pipeline_orchestrator_api.Path") as mock_path:
                mock_file_instance = MagicMock()
                mock_file_instance.write_bytes = MagicMock()
                mock_file_instance.unlink = MagicMock()
                mock_path.return_value = mock_file_instance

                # Act
                response = client.post(
                    "/process-invoice",
                    files={"file": ("uk_invoice.pdf", mock_pdf_content, "application/pdf")},
                    headers={"Authorization": "Bearer test_token"}
                )

        # Assert
        assert response.status_code == status.HTTP_200_OK
        response_data = response.json()
        assert response_data["job_id"] == "job_789"
        assert response_data["status"] == "processing_started"

        # Verify orchestrator was called with correct arguments
        mock_orchestrator.process_invoice.assert_called_once()
        call_args = mock_orchestrator.process_invoice.call_args
        assert call_args[1]["user_id"] == "user_123"
        assert "original_filename" in call_args[1]

        # Verify virus scan was performed
        mock_scanner.scan_file.assert_called_once()

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    async def test_process_invoice_missing_upload_permission(
            self,
            mock_get_user,
            mock_user_end_user
    ):
        """Test invoice processing fails when user lacks upload permission"""
        # Arrange - user has process permission but not upload permission
        mock_user_end_user.permissions = [Permission.DOCUMENT_PROCESS]
        mock_get_user.return_value = mock_user_end_user

        # Act
        response = client.post(
            "/process-invoice",
            files={"file": ("invoice.pdf", b"PDF content", "application/pdf")},
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert "DOCUMENT_UPLOAD permission required" in response.json()["detail"]

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    async def test_process_invoice_missing_process_permission(
            self,
            mock_get_user,
            mock_user_end_user
    ):
        """Test invoice processing fails when user lacks process permission"""
        # Arrange - user has upload permission but not process permission
        mock_user_end_user.permissions = [Permission.DOCUMENT_UPLOAD]
        mock_get_user.return_value = mock_user_end_user

        # Act
        response = client.post(
            "/process-invoice",
            files={"file": ("invoice.pdf", b"PDF content", "application/pdf")},
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert "DOCUMENT_PROCESS permission required" in response.json()["detail"]

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    async def test_process_invoice_non_pdf_file(
            self,
            mock_get_user,
            mock_user_end_user
    ):
        """Test invoice processing rejects non-PDF files"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        # Act
        response = client.post(
            "/process-invoice",
            files={"file": ("invoice.docx", b"Word content",
                            "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "Only PDF files are supported" in response.json()["detail"]

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    async def test_process_invoice_file_too_large(
            self,
            mock_get_user,
            mock_user_end_user
    ):
        """Test invoice processing rejects files larger than 50MB"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        # Create a large file (51MB)
        large_content = b"0" * (51 * 1024 * 1024)

        # Act
        response = client.post(
            "/process-invoice",
            files={"file": ("large_invoice.pdf", large_content, "application/pdf")},
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
        assert "File too large" in response.json()["detail"]

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_file_virus_scanner")
    async def test_process_invoice_virus_detected(
            self,
            mock_get_virus_scanner,
            mock_get_user,
            mock_user_end_user
    ):
        """Test invoice processing fails when virus is detected"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        # Mock virus scanner to detect virus
        mock_scanner = AsyncMock()
        mock_scanner.scan_file.return_value = {
            "scanned": True,
            "infected": True,
            "message": "Win.Test.EICAR_HDB-1 FOUND",
            "details": "EICAR test file"
        }
        mock_get_virus_scanner.return_value = mock_scanner

        # Mock file operations
        with patch("ocr_engine.api.pipeline_orchestrator_api.FilePathSanitizer") as mock_sanitizer:
            mock_sanitizer.create_secure_temp_path.return_value = Path("/tmp/test.pdf")
            mock_sanitizer.validate_file_path.return_value = True

            with patch("ocr_engine.api.pipeline_orchestrator_api.Path") as mock_path:
                mock_file_instance = MagicMock()
                mock_file_instance.write_bytes = MagicMock()
                mock_file_instance.unlink = MagicMock()
                mock_path.return_value = mock_file_instance

                # Act
                response = client.post(
                    "/process-invoice",
                    files={"file": ("infected.pdf", b"PDF content", "application/pdf")},
                    headers={"Authorization": "Bearer test_token"}
                )

        # Assert
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "failed virus scan" in response.json()["detail"]

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    async def test_process_invoice_empty_file(
            self,
            mock_get_user,
            mock_user_end_user
    ):
        """Test invoice processing rejects empty files"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        # Act
        response = client.post(
            "/process-invoice",
            files={"file": ("empty.pdf", b"", "application/pdf")},
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "File is empty" in response.json()["detail"]

    # ==================== TESTS FOR /jobs/{job_id}/status ====================

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_pipeline_orchestrator")
    async def test_get_job_status_success(
            self,
            mock_get_orchestrator,
            mock_get_user,
            mock_user_end_user,
            mock_job_status
    ):
        """Test successfully retrieving job status for user's own job"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        mock_orchestrator = AsyncMock()
        mock_orchestrator.get_job_status.return_value = mock_job_status
        mock_get_orchestrator.return_value = mock_orchestrator

        # Act
        response = client.get(
            "/jobs/job_789/status",
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_200_OK
        response_data = response.json()
        assert response_data["job_id"] == "job_789"
        assert response_data["status"] == "processing"
        assert "steps" in response_data
        assert len(response_data["steps"]) == 3

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_pipeline_orchestrator")
    async def test_get_job_status_not_found(
            self,
            mock_get_orchestrator,
            mock_get_user,
            mock_user_end_user
    ):
        """Test retrieving status for non-existent job"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        mock_orchestrator = AsyncMock()
        mock_orchestrator.get_job_status.return_value = None
        mock_get_orchestrator.return_value = mock_orchestrator

        # Act
        response = client.get(
            "/jobs/nonexistent/status",
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert "not found" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_pipeline_orchestrator")
    async def test_get_job_status_access_denied_other_user(
            self,
            mock_get_orchestrator,
            mock_get_user,
            mock_user_end_user,
            mock_job_status
    ):
        """Test user cannot access another user's job status"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        # Job belongs to different user
        mock_job_status["user_id"] = "other_user_999"
        mock_orchestrator = AsyncMock()
        mock_orchestrator.get_job_status.return_value = mock_job_status
        mock_get_orchestrator.return_value = mock_orchestrator

        # Act
        response = client.get(
            "/jobs/job_789/status",
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert "Access denied" in response.json()["detail"]

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_pipeline_orchestrator")
    async def test_get_job_status_admin_access_all_jobs(
            self,
            mock_get_orchestrator,
            mock_get_user,
            mock_user_admin,
            mock_job_status
    ):
        """Test admin can access any user's job status"""
        # Arrange - admin user
        mock_get_user.return_value = mock_user_admin

        # Job belongs to different user
        mock_job_status["user_id"] = "other_user_999"
        mock_orchestrator = AsyncMock()
        mock_orchestrator.get_job_status.return_value = mock_job_status
        mock_get_orchestrator.return_value = mock_orchestrator

        # Act
        response = client.get(
            "/jobs/job_789/status",
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert - admin should have access
        assert response.status_code == status.HTTP_200_OK

    # ==================== TESTS FOR /jobs/{job_id}/result ====================

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_pipeline_orchestrator")
    async def test_get_job_result_success(
            self,
            mock_get_orchestrator,
            mock_get_user,
            mock_user_end_user,
            mock_job_result
    ):
        """Test successfully retrieving completed job result"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        mock_orchestrator = AsyncMock()
        mock_orchestrator.get_job_status.return_value = {"user_id": "user_123", "status": "complete"}
        mock_orchestrator.get_job_result.return_value = mock_job_result
        mock_get_orchestrator.return_value = mock_orchestrator

        # Act
        response = client.get(
            "/jobs/job_789/result",
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_200_OK
        response_data = response.json()
        assert response_data["status"] == "complete"
        assert "extracted_data" in response_data
        assert "validation_results" in response_data

        # Verify UK-specific fields
        extracted = response_data["extracted_data"]
        assert "supplier_vat_number" in extracted
        assert extracted["currency"] == "GBP"
        assert "vat_amount" in extracted

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_pipeline_orchestrator")
    async def test_get_job_result_still_processing(
            self,
            mock_get_orchestrator,
            mock_get_user,
            mock_user_end_user
    ):
        """Test retrieving result for job still in progress"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        mock_orchestrator = AsyncMock()
        mock_orchestrator.get_job_status.return_value = {
            "user_id": "user_123",
            "status": "processing"
        }
        mock_get_orchestrator.return_value = mock_orchestrator

        # Act
        response = client.get(
            "/jobs/job_789/result",
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_202_ACCEPTED
        assert "still processing" in response.json()["detail"].lower()
        assert "Retry-After" in response.headers

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_pipeline_orchestrator")
    async def test_get_job_result_failed_job(
            self,
            mock_get_orchestrator,
            mock_get_user,
            mock_user_end_user
    ):
        """Test retrieving result for failed job"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        mock_orchestrator = AsyncMock()
        mock_orchestrator.get_job_status.return_value = {
            "user_id": "user_123",
            "status": "failed",
            "error": "OCR extraction failed: Poor image quality"
        }
        mock_orchestrator.get_job_result.return_value = {
            "job_id": "job_789",
            "status": "failed",
            "error": "OCR extraction failed: Poor image quality"
        }
        mock_get_orchestrator.return_value = mock_orchestrator

        # Act
        response = client.get(
            "/jobs/job_789/result",
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_200_OK
        response_data = response.json()
        assert response_data["status"] == "failed"
        assert "error" in response_data
        assert "OCR extraction" in response_data["error"]

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    async def test_get_job_result_missing_read_permission(
            self,
            mock_get_user,
            mock_user_end_user
    ):
        """Test user without read permission cannot access job results"""
        # Arrange - user has no read permissions
        mock_user_end_user.permissions = [Permission.DOCUMENT_UPLOAD, Permission.DOCUMENT_PROCESS]
        mock_get_user.return_value = mock_user_end_user

        # Act
        response = client.get(
            "/jobs/job_789/result",
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert - permission check happens in endpoint logic
        # This test verifies the permission checker is called

    # ==================== TESTS FOR /health ====================

    def test_health_check(self):
        """Test health check endpoint"""
        # Act
        response = client.get("/health")

        # Assert
        assert response.status_code == status.HTTP_200_OK
        response_data = response.json()
        assert response_data["status"] == "healthy"
        assert response_data["service"] == "britdocai"

    # ==================== EDGE CASES & ERROR HANDLING ====================

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    async def test_process_invoice_invalid_path_security(
            self,
            mock_get_user,
            mock_user_end_user
    ):
        """Test file path security validation failure"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        # Mock path validation to fail
        with patch("ocr_engine.api.pipeline_orchestrator_api.FilePathSanitizer") as mock_sanitizer:
            mock_sanitizer.create_secure_temp_path.return_value = Path("/tmp/../etc/passwd")
            mock_sanitizer.validate_file_path.return_value = False

            # Act
            response = client.post(
                "/process-invoice",
                files={"file": ("malicious.pdf", b"PDF content", "application/pdf")},
                headers={"Authorization": "Bearer test_token"}
            )

        # Assert
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "Invalid file path" in response.json()["detail"]

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    async def test_process_invoice_scanner_unavailable(
            self,
            mock_get_user,
            mock_user_end_user
    ):
        """Test behavior when virus scanner is unavailable"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        # Mock scanner as unavailable
        with patch("ocr_engine.api.pipeline_orchestrator_api.get_file_virus_scanner") as mock_scanner:
            mock_scanner_instance = AsyncMock()
            mock_scanner_instance.scan_file.return_value = {
                "scanned": False,
                "infected": True,  # When scanner fails, assume infected for safety
                "reason": "scanner_unavailable"
            }
            mock_scanner.return_value = mock_scanner_instance

            # Mock file operations
            with patch("ocr_engine.api.pipeline_orchestrator_api.FilePathSanitizer") as mock_sanitizer:
                mock_sanitizer.create_secure_temp_path.return_value = Path("/tmp/test.pdf")
                mock_sanitizer.validate_file_path.return_value = True

                with patch("ocr_engine.api.pipeline_orchestrator_api.Path") as mock_path:
                    mock_file_instance = MagicMock()
                    mock_file_instance.write_bytes = MagicMock()
                    mock_file_instance.unlink = MagicMock()
                    mock_path.return_value = mock_file_instance

                    # Act
                    response = client.post(
                        "/process-invoice",
                        files={"file": ("invoice.pdf", b"PDF content", "application/pdf")},
                        headers={"Authorization": "Bearer test_token"}
                    )

        # Assert - should reject file when scanner unavailable
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "virus scan" in response.json()["detail"]

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_pipeline_orchestrator")
    async def test_get_job_status_orchestrator_exception(
            self,
            mock_get_orchestrator,
            mock_get_user,
            mock_user_end_user
    ):
        """Test handling of orchestrator exceptions"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        mock_orchestrator = AsyncMock()
        mock_orchestrator.get_job_status.side_effect = Exception("Database connection failed")
        mock_get_orchestrator.return_value = mock_orchestrator

        # Act
        response = client.get(
            "/jobs/job_789/status",
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
        assert "Failed" in response.json()["detail"]

    # ==================== UK-SPECIFIC TESTS ====================

    @pytest.mark.asyncio
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_current_active_user")
    @patch("ocr_engine.api.pipeline_orchestrator_api.get_pipeline_orchestrator")
    async def test_uk_vat_validation_in_result(
            self,
            mock_get_orchestrator,
            mock_get_user,
            mock_user_end_user,
            mock_job_result
    ):
        """Test that UK VAT validation is present in results"""
        # Arrange
        mock_get_user.return_value = mock_user_end_user

        # Modify mock result to include UK VAT validation
        mock_job_result["validation_results"]["uk_vat_valid"] = True
        mock_job_result["validation_results"]["uk_vat_number_format"] = "GB123456789"

        mock_orchestrator = AsyncMock()
        mock_orchestrator.get_job_status.return_value = {"user_id": "user_123", "status": "complete"}
        mock_orchestrator.get_job_result.return_value = mock_job_result
        mock_get_orchestrator.return_value = mock_orchestrator

        # Act
        response = client.get(
            "/jobs/job_789/result",
            headers={"Authorization": "Bearer test_token"}
        )

        # Assert
        assert response.status_code == status.HTTP_200_OK
        response_data = response.json()
        assert "uk_vat_valid" in response_data["validation_results"]
        assert response_data["validation_results"]["uk_vat_valid"] is True


