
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
def api_base_url():
    return os.getenv("API_URL", "http://localhost:8000")
