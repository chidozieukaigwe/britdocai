"""
Test fixtures for Pipeline Orchestrator API
"""
import sys
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient

# Add src directory to Python path
src_path = Path(__file__).parent.parent / "src"
sys.path.insert(0, str(src_path))

# Add app directory to Python path
app_path = Path(__file__).parent.parent / "app"
sys.path.insert(0, str(app_path))

# Import your FastAPI app
from app.main import app  # Or wherever your FastAPI app is defined
from ocr_engine.config.dependencies import (get_file_virus_scanner,
                                            get_pipeline_orchestrator)
from user_management.auth.auth import get_current_active_user, get_current_user
from user_management.models.permissions import Permission
from user_management.models.user_models import UserDB, UserRole, UserStatus


@pytest.fixture
def test_client():
    """Test client for FastAPI"""
    return TestClient(app)


@pytest.fixture
def mock_user():
    """Create a mock authenticated user"""
    return UserDB(
        id=str(uuid.uuid4()),
        email="test@example.com",
        full_name="Test User",
        role=UserRole.END_USER,
        status=UserStatus.ACTIVE,
        hashed_password="hashed_password",
        created_at=datetime.now(),
        updated_at=datetime.now(),
        email_verified=True,
        quota_limit=100,
        current_usage=0,
    )


@pytest.fixture
def mock_admin_user():
    """Create a mock admin user"""
    return UserDB(
        id=str(uuid.uuid4()),
        email="admin@example.com",
        full_name="Admin User",
        role=UserRole.ADMIN,
        status=UserStatus.ACTIVE,
        hashed_password="hashed_password",
        created_at=datetime.now(),
        updated_at=datetime.now(),
        email_verified=True,
        quota_limit=1000,
        current_usage=0,
    )


@pytest.fixture
def mock_pdf_file():
    """Create a mock PDF file for testing"""
    # Create a minimal valid PDF file
    content = b"%PDF-1.4\n1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj\n2 0 obj\n<</Type/Pages/Kids[]/Count 0>>\nendobj\nxref\n0 3\n0000000000 65535 f \n0000000010 00000 n \n0000000053 00000 n \ntrailer\n<</Size 3/Root 1 0 R>>\nstartxref\n68\n%%EOF"

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(content)
        temp_path = Path(f.name)

    yield temp_path

    # Cleanup
    if temp_path.exists():
        temp_path.unlink()


@pytest.fixture
def mock_job_result():
    """Mock job result for testing"""
    return {
        "job_id": "inv_20240101_123456_abc123",
        "status": "complete",
        "user_id": str(uuid.uuid4()),
        "filename": "invoice.pdf",
        "created_at": datetime.now().isoformat(),
        "updated_at": datetime.now().isoformat(),
        "result": {
            "extracted_data": {
                "supplier_name": "Test Supplier Ltd",
                "invoice_number": "INV-001",
                "invoice_date": "2024-01-01",
                "total_amount": 100.00,
                "vat_amount": 20.00,
                "net_amount": 80.00,
            },
            "validation_results": {
                "hmrc_valid": True,
                "vat_number_valid": True,
                "business_validation": "PASSED",
            },
        },
    }


@pytest_asyncio.fixture
async def mock_pipeline_orchestrator():
    """Mock pipeline orchestrator"""
    orchestrator = AsyncMock()

    # Mock process_invoice
    orchestrator.process_invoice = AsyncMock(
        return_value=f"inv_{datetime.now().strftime('%Y%m%d%H%M%S')}_abc123"
    )

    # Mock get_job_status
    orchestrator.get_job_status = AsyncMock(
        return_value={
            "job_id": "inv_20240101_123456_abc123",
            "status": "processing",
            "user_id": str(uuid.uuid4()),
            "current_step": "uk_invoice_processing",
        }
    )

    # Mock get_job_result
    orchestrator.get_job_result = AsyncMock(
        return_value={
            "status": "complete",
            "result": {"extracted_data": {"test": "data"}},
        }
    )

    return orchestrator


@pytest.fixture
def mock_infra_services():
    """Create mocked services"""
    # Mock infrastructure registry
    with patch(
        "ocr_engine.config.dependencies.infrastructure_registry.is_initialized"
    ) as mock_is_initialized:
        mock_is_initialized.return_value = True

        # Mock DatabaseService
        with patch(
            "ocr_engine.config.dependencies.DatabaseService"
        ) as MockDatabaseService:
            mock_db_service = MagicMock()
            mock_db_service.pdf_jobs = MagicMock()
            mock_db_service.usage_records = MagicMock()
            MockDatabaseService.return_value = mock_db_service

            yield {
                "db_service": mock_db_service,
                "MockDatabaseService": MockDatabaseService,
            }


@pytest.fixture
def mock_virus_scanner():
    """Mock virus scanner"""
    scanner = AsyncMock()
    scanner.scan_file = AsyncMock(return_value={"infected": False, "scanned": True})
    return scanner


@pytest.fixture
def override_dependencies(mock_pipeline_orchestrator, mock_virus_scanner, mock_user):
    """Override FastAPI dependencies for testing"""

    def override_get_current_user():
        return mock_user

    def override_get_current_active_user():
        return mock_user

    def override_get_pipeline_orchestrator():
        return mock_pipeline_orchestrator

    def override_get_file_virus_scanner():
        return mock_virus_scanner

    app.dependency_overrides[get_current_user] = override_get_current_user
    app.dependency_overrides[get_current_active_user] = override_get_current_active_user
    app.dependency_overrides[
        get_pipeline_orchestrator
    ] = override_get_pipeline_orchestrator
    app.dependency_overrides[get_file_virus_scanner] = override_get_file_virus_scanner

    yield

    # Clear overrides after test
    app.dependency_overrides.clear()
