
"""
Pytest configuration with path setup.
"""
import shutil
import sys
from pathlib import Path
import os
from datetime import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import asyncio
import logging
import os
from unittest.mock import Mock, AsyncMock, patch, MagicMock

# Add src directory to Python path
src_path = Path(__file__).parent.parent / 'src'
sys.path.insert(0, str(src_path))

# Add app directory to Python path
app_path = Path(__file__).parent.parent / 'app'
sys.path.insert(0, str(app_path))

# Configure test environment
os.environ["ENVIRONMENT"] = "test"
os.environ["STORAGE_BUCKET"] = "test-bucket"

# Configure test logging
logging.basicConfig(level=logging.WARNING)

@pytest.fixture(autouse=True)
def setup_logging():
    """Setup logging for tests"""
    import logging
    logging.basicConfig(level=logging.WARNING)  # Reduce noise during tests

@pytest.fixture(scope="function")
def mock_storage_client():
    """Mock S3 client"""
    mock_client = Mock()
    mock_client.upload_fileobj = Mock()
    mock_client.put_object = Mock()
    mock_client.generate_presigned_url = Mock(return_value="https://presigned.url/test")
    mock_client.download_file = Mock()
    mock_client.copy = Mock()
    mock_client.delete_object = Mock()
    mock_client.list_objects_v2 = Mock()
    mock_client.head_object = Mock()
    return mock_client


@pytest.fixture(scope="function")
def storage_config():
    """Storage configuration"""
    return {
        "bucket_name": "test-bucket",
        "max_file_size_mb": 100,
        "base_path": "test/path"
    }


@pytest.fixture(scope="function")
def storage_service(mock_storage_client, storage_config):
    """Create StorageService instance with mocks - SYNC VERSION"""
    from ocr_engine.config.infrastructure.registry import infrastructure_registry

    # Clear and setup registry
    infrastructure_registry.clear()
    infrastructure_registry.register("storage_client", mock_storage_client)
    infrastructure_registry.register("storage_config", storage_config)

    # Mock CloudPathService
    mock_path_service = Mock()
    mock_path_service.generate_path = Mock(return_value="documents/raw/test-uuid/test.pdf")
    mock_path_service.get_local_cache_path = Mock(return_value=Mock())
    mock_path_service.generate_presigned_url = Mock(return_value="https://presigned.url/test")

    with patch('services.storage.CloudPathService', return_value=mock_path_service):
        from services.storage import StorageService
        service = StorageService()
        yield service

    # Cleanup
    infrastructure_registry.clear()


@pytest.fixture
def sample_file_data():
    """Create sample file data"""
    import io
    return io.BytesIO(b"Test PDF content")


@pytest.fixture
def mock_config():
    """Mock configuration"""
    config = MagicMock()
    config.secret_key = "test-secret-key-for-jwt-tokens"
    config.api.algorithm = "HS256"
    config.api.token_expire_minutes = 30
    config.api.refresh_token_expire_days = 7
    config.frontend_url = "http://localhost:3000"
    return config

@pytest.fixture
def mock_encryption_service():
    """Mock encryption service"""
    mock = Mock()
    mock.encrypt_data = Mock(return_value=b"encrypted_data")

    # Create a simple decrypt_file that copies "encrypted" to "decrypted"
    def mock_decrypt_file(src, dst):
        with open(src, 'rb') as f_src, open(dst, 'wb') as f_dst:
            # Simulate decryption by writing test data
            f_dst.write(b"decrypted_content")

    mock.decrypt_file = Mock(side_effect=mock_decrypt_file)

    return mock

@pytest.fixture
def anyio_backend():
    """Configure anyio backend for async tests."""
    return 'asyncio'

@pytest.fixture
def test_app():
    """Create a test FastAPI app"""
    from ocr_engine.pdf_processor.api.v1.pdf_processing import router
    app = FastAPI()
    app.include_router(router)
    return app

@pytest.fixture
def test_client(test_app):
    """Create a test client for the FastAPI app"""
    return TestClient(test_app)

# Mock PDF content for tests
@pytest.fixture
def valid_pdf_content():
    """Valid PDF content for testing"""
    return b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\nxref\n0 2\ntrailer\n<<>>\nstartxref\n10\n%%EOF"

@pytest.fixture
def invalid_pdf_content():
    """Invalid PDF content for testing"""
    return b"Not a PDF file"

@pytest.fixture
def large_pdf_content():
    """Large PDF content for size testing"""
    return b"%PDF-1.4\n" + (b"0" * 1024 * 1024)  # 1MB PDF

# Test user data
@pytest.fixture
def test_user_id():
    return "test_user_123"

@pytest.fixture
def test_job_id():
    return "test_job_456"

@pytest.fixture(scope="session")
def test_data_dir():
    """Get test data directory"""
    data_dir = Path(__file__).parent / "test_data"
    data_dir.mkdir(exist_ok=True)
    return data_dir


@pytest.fixture
def mock_cv2():
    """Mock cv2 module to avoid actual image processing in unit tests"""
    import sys
    cv2_mock = sys.modules.get('cv2', None)
    if cv2_mock is None:
        cv2_mock = type(sys)('cv2')
        sys.modules['cv2'] = cv2_mock

    # Mock commonly used functions
    cv2_mock.imwrite = lambda *args, **kwargs: True
    cv2_mock.cvtColor = lambda img, code: img
    cv2_mock.Canny = lambda img, t1, t2: img

    return cv2_mock


@pytest.fixture(autouse=True)
def cleanup_temp_dirs():
    """Auto-cleanup temporary directories after each test"""
    temp_dirs = []

    yield

    for temp_dir in temp_dirs:
        if os.path.exists(temp_dir):
            try:
                shutil.rmtree(temp_dir)
            except:
                pass