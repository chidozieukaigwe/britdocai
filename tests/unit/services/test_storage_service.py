# tests/services/test_storage.py
"""
Production-grade tests for StorageService.
Tests cover encryption, cloud operations, edge cases, and error handling.
"""

import pytest
import asyncio
import io
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch, AsyncMock, MagicMock, call
import uuid
import cv2
import numpy as np
from botocore.exceptions import ClientError

from services.storage import StorageService

pytestmark = pytest.mark.unit

@pytest.fixture
def mock_storage_client():
    """Mock S3 client."""
    client = Mock()
    client.put_object = Mock()
    client.download_file = Mock()
    client.copy = Mock()
    client.list_objects_v2 = Mock()
    client.head_object = Mock()
    client.generate_presigned_url = Mock()
    client.upload_fileobj = Mock()
    client.delete_object = Mock()
    return client


@pytest.fixture
def mock_storage_config():
    """Mock storage configuration."""
    return {
        "bucket_name": "test-bucket",
        "max_file_size_mb": 100
    }


@pytest.fixture
def mock_infrastructure_registry(mock_storage_client, mock_storage_config):
    """Mock infrastructure registry."""
    registry = Mock()
    registry.get = Mock(side_effect=lambda x: {
        "storage_client": mock_storage_client,
        "storage_config": mock_storage_config
    }.get(x))
    return registry


@pytest.fixture
def mock_path_service():
    """Mock CloudPathService."""
    service = Mock()
    return service


@pytest.fixture
def mock_encryption_service():
    """Mock DocumentEncryptionService."""
    service = Mock()
    service.encrypt_data = Mock(return_value=b"encrypted_data")
    service.decrypt_file = Mock()
    return service


@pytest.fixture
def storage_service(mock_infrastructure_registry, mock_path_service, mock_encryption_service):
    """Create StorageService instance with mocked dependencies."""
    with patch('services.storage.infrastructure_registry', mock_infrastructure_registry):
        with patch('services.storage.CloudPathService', return_value=mock_path_service):
            with patch('services.storage.get_encryption_service',
                      return_value=mock_encryption_service):
                service = StorageService()
                return service


@pytest.fixture
def sample_file_data():
    """Generate sample binary file data."""
    return io.BytesIO(b"Sample PDF content for testing")


@pytest.fixture
def sample_image_bytes():
    """Generate sample image bytes."""
    return b"fake image data"


@pytest.fixture
def sample_opencv_image():
    """Generate sample OpenCV image."""
    return np.random.randint(0, 255, (100, 100, 3), dtype=np.uint8)


@pytest.fixture
def sample_user_id():
    """Sample user ID for testing."""
    return "user-12345"


@pytest.fixture
def sample_document_id():
    """Sample document ID for testing."""
    return "doc-67890"


@pytest.fixture
def sample_filename():
    """Sample filename for testing."""
    return "test_document.pdf"


class TestStorageServiceInitialization:
    """Tests for StorageService initialization."""

    def test_initialization_success(self, mock_infrastructure_registry):
        """Test successful initialization."""
        with patch('services.storage.infrastructure_registry',
                   mock_infrastructure_registry):
            # Mock the encryption service to avoid environment variable dependency
            mock_encryption_service = Mock()
            mock_encryption_service.encrypt_data = Mock(return_value=b"encrypted_data")
            mock_encryption_service.decrypt_file = Mock()

            with patch('services.storage.get_encryption_service',
                       return_value=mock_encryption_service):
                service = StorageService()
                assert service.bucket == "test-bucket"
                assert service.max_file_size_mb == 100
                assert service.client is not None
                assert service.config is not None
                assert service.path_service is not None
                assert service.encryption_service is not None
    
    def test_initialization_missing_client(self):
        """Test initialization fails when storage client is missing."""
        with patch('services.storage.infrastructure_registry.get',
                  return_value=None):
            with pytest.raises(RuntimeError, match="Storage not initialized"):
                StorageService()
    
    def test_initialization_missing_config(self):
        """Test initialization fails when storage config is missing."""
        with patch('services.storage.infrastructure_registry.get',
                  side_effect=lambda x: {"storage_client": Mock()}.get(x, None)):
            with pytest.raises(RuntimeError, match="Storage not initialized"):
                StorageService()


class TestFilenameSanitization:
    """Tests for _sanitize_filename method."""

    @pytest.mark.parametrize("input_filename,expected_result", [
        # Basic sanitization
        ("normal_file.pdf", "normal_file.pdf"),
        ("file with spaces.txt", "file with spaces.txt"),
        ("UPPERCASE.PDF", "UPPERCASE.PDF"),

        # Path traversal prevention - os.path.basename extracts filename only
        ("../../../etc/passwd", "passwd"),
        ("..\\..\\windows\\system32", "windows_system32"),
        ("file..name.pdf", "file_name.pdf"),

        # Special characters
        ("file$name@test#123.pdf", "file_name_test_123.pdf"),
        ("file%name&test.pdf", "file_name_test.pdf"),

        # Files with multiple dots
        ("archive.tar.gz", "archive.tar.gz"),
        ("version.1.2.3.zip", "version.1.2.3.zip"),

        # Control characters and null bytes
        ("file\x00name.pdf", "filename.pdf"),
        ("file\nname.pdf", "filename.pdf"),

        # Leading/trailing characters
        ("  file.pdf  ", "file.pdf"),
        ("..file.pdf..", "file.pdf"),
        ("---file.pdf---", "file.pdf"),
        ("__file__.pdf", "file_.pdf"),

        # International characters (if applicable)
        ("résumé.pdf", "résumé.pdf"),
        ("café_menu.jpg", "café_menu.jpg"),

        # Very long filenames
        ("a" * 300, "a" * 255),

        # Edge cases that trigger ValueError
        ("", ValueError),  # Empty string
        (None, ValueError),  # None input

        # Edge cases that become "sanitized_file" after processing
        ("   ", "sanitized_file"),  # CHANGED: whitespace-only becomes empty after strip
        ("...", "sanitized_file"),  # All dots stripped, becomes empty
        ("---", "sanitized_file"),  # All hyphens stripped, becomes empty
        ("___", "sanitized_file"),  # All underscores stripped, becomes empty
        ("\x00\x01\x02", "sanitized_file"),  # Control chars removed, becomes empty
        (".-_.-", "sanitized_file"),  # Mixed special chars all stripped
    ])
    def test_sanitize_filename(self, storage_service, input_filename, expected_result):
        """Test filename sanitization for various inputs."""
        if expected_result is ValueError:
            # Test that ValueError is raised for truly invalid inputs
            with pytest.raises(ValueError, match="Filename must be a non-empty string"):
                storage_service._sanitize_filename(input_filename)
        else:
            result = storage_service._sanitize_filename(input_filename)

            # Basic assertions for all valid cases
            assert isinstance(result, str)
            assert len(result) <= 255
            assert '..' not in result
            assert not result.startswith((' ', '.', '-', '_'))
            assert not result.endswith((' ', '.', '-', '_'))

            # Specific expected result
            assert result == expected_result
    
    def test_sanitize_filename_invalid_input(self, storage_service):
        """Test sanitization with invalid inputs."""
        with pytest.raises(ValueError, match="Filename must be a non-empty string"):
            storage_service._sanitize_filename("")
        
        with pytest.raises(ValueError, match="Filename must be a non-empty string"):
            storage_service._sanitize_filename(None)
        
        with pytest.raises(ValueError):
            storage_service._sanitize_filename(123)  # Non-string input


class TestPathGeneration:
    """Tests for path generation methods."""
    
    def test_generate_user_aware_path(self, storage_service):
        """Test generating secure user-aware paths."""
        path = storage_service._generate_user_aware_path(
            user_id="user-123",
            document_id="doc-456",
            filename="test.pdf",
            file_type="documents"
        )
        
        assert path.startswith("users/")
        assert "user-123" in path
        assert "doc-456" in path
        assert "test.pdf" in path
        assert "documents" in path
        assert ".." not in path
        assert not path.startswith('/')

    def test_generate_user_aware_path_with_special_chars(self, storage_service):
        """Test path generation with special characters in inputs."""
        path = storage_service._generate_user_aware_path(
            user_id="user/../../etc",
            document_id="doc#123$456",
            filename="file%name.pdf",
            file_type="documents"
        )

        # Should not contain path traversal sequences
        assert '..' not in path

        # Special characters should be replaced with underscores
        assert '%' not in path
        assert '$' not in path
        assert '#' not in path

        # The basename "etc" is valid after removing path components
        # Actually check that the path components are sanitized
        parts = path.split('/')
        assert len(parts) >= 4
        assert parts[0] == 'users'
        assert parts[1] == 'etc'  # user_id sanitized to just 'etc'
        assert parts[2] == 'documents'
        assert parts[3] == 'doc_123_456'  # document_id with special chars replaced
        assert 'file_name.pdf' in parts[-1]  # filename with % replaced

    def test_generate_user_aware_path_with_unsafe_inputs(self, storage_service):
        """Test that unsafe inputs are properly sanitized."""
        test_cases = [
            {
                "user_id": "../../../etc",
                "document_id": "../config",
                "filename": "../../shadow",
                "file_type": ".."
            },
            {
                "user_id": "user\0id",
                "document_id": "doc\nid",
                "filename": "file\tname.pdf",
                "file_type": "type\r"
            },
            {
                "user_id": "user/with/slashes",
                "document_id": "doc#with$special@chars",
                "filename": "file%name&test.pdf",
                "file_type": "type|with>redirects"
            },
        ]

        for test_case in test_cases:
            path = storage_service._generate_user_aware_path(**test_case)

            # Security checks
            assert '..' not in path, f"Path contains '..': {path}"
            assert not path.startswith('/'), f"Path starts with '/': {path}"
            assert '//' not in path, f"Path contains '//': {path}"

            # Should always start with users/
            assert path.startswith('users/'), f"Path doesn't start with 'users/': {path}"

            # No null bytes or control characters
            for char in path:
                assert ord(char) >= 32 and ord(char) != 127, f"Invalid character in path: {path}"

    def test_parse_object_key(self, storage_service):
        """Test parsing object keys."""
        test_cases = [
            (
                "users/user-123/documents/doc-456/test.pdf",
                {
                    "user_id": "user-123",
                    "file_type": "documents",
                    "document_id": "doc-456",
                    "filename": "test.pdf"
                }
            ),
            (
                "users/user-123/images/doc-456/page_1.jpg",
                {
                    "user_id": "user-123",
                    "file_type": "images",
                    "document_id": "doc-456",
                    "filename": "page_1.jpg"
                }
            ),
            (
                "users/user-123/processed/doc-456/final.pdf",
                {
                    "user_id": "user-123",
                    "file_type": "processed",
                    "document_id": "doc-456",
                    "filename": "final.pdf"
                }
            ),
            (
                "invalid/path/format",
                {}
            ),
            (
                "",
                {}
            ),
        ]
        
        for object_key, expected in test_cases:
            result = storage_service.parse_object_key(object_key)
            assert result == expected


class TestEncryptedDocumentUpload:
    """Tests for encrypted document upload functionality."""
    
    @pytest.mark.asyncio
    async def test_upload_encrypted_document_success(
        self, storage_service, sample_file_data, sample_user_id, sample_filename
    ):
        """Test successful encrypted document upload."""
        # Mock dependencies
        mock_client = storage_service.client
        mock_encryption = storage_service.encryption_service
        
        # Call method
        result = await storage_service.upload_encrypted_document(
            file_data=sample_file_data,
            filename=sample_filename,
            user_id=sample_user_id,
            content_type="application/pdf",
            metadata={"custom": "data"}
        )
        
        # Verify calls
        sample_file_data.seek(0)  # Reset for reading
        file_content = sample_file_data.read()
        
        mock_encryption.encrypt_data.assert_called_once_with(file_content)
        
        mock_client.put_object.assert_called_once()
        call_args = mock_client.put_object.call_args
        
        assert call_args[1]['Bucket'] == "test-bucket"
        assert call_args[1]['Body'] == b"encrypted_data"
        assert call_args[1]['ContentType'] == "application/pdf"
        
        metadata = call_args[1]['Metadata']
        assert metadata['user_id'] == sample_user_id
        assert metadata['original_filename'] == sample_filename
        assert metadata['encrypted'] == "true"
        assert metadata['encryption_algorithm'] == "AES-256"
        assert metadata['custom'] == "data"
        
        # Verify result
        assert 'document_id' in result
        assert 'object_key' in result
        assert result['encrypted'] is True
        assert result['s3_uri'].startswith("s3://test-bucket/")
    
    @pytest.mark.asyncio
    async def test_upload_encrypted_document_with_existing_id(
        self, storage_service, sample_file_data, sample_user_id
    ):
        """Test upload with existing document ID."""
        test_doc_id = "existing-doc-123"
        
        result = await storage_service.upload_encrypted_document(
            file_data=sample_file_data,
            filename="test.pdf",
            user_id=sample_user_id,
            document_id=test_doc_id
        )
        
        assert result['document_id'] == test_doc_id

    @pytest.mark.asyncio
    async def test_upload_encrypted_document_encryption_failure(
            self, storage_service, sample_file_data, sample_user_id
    ):
        """Test upload when encryption fails."""
        storage_service.encryption_service.encrypt_data.side_effect = Exception("Encryption failed")

        with pytest.raises(Exception) as exc_info:
            await storage_service.upload_encrypted_document(
                file_data=sample_file_data,
                filename="test.pdf",
                user_id=sample_user_id
            )

        # The original exception is re-raised
        assert str(exc_info.value) == "Encryption failed"
        # Or check that it contains the error
        assert "Encryption failed" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_upload_encrypted_document_s3_failure(
            self, storage_service, sample_file_data, sample_user_id
    ):
        """Test upload when S3 operation fails."""
        storage_service.client.put_object.side_effect = ClientError(
            {'Error': {'Code': 'AccessDenied'}},
            'PutObject'
        )

        with pytest.raises(ClientError) as exc_info:
            await storage_service.upload_encrypted_document(
                file_data=sample_file_data,
                filename="test.pdf",
                user_id=sample_user_id
            )

        # Verify it's the right ClientError
        assert exc_info.value.response['Error']['Code'] == 'AccessDenied'
        assert 'PutObject' in str(exc_info.value)
    
    @pytest.mark.asyncio
    async def test_upload_document_backward_compatibility(
        self, storage_service, sample_file_data, sample_user_id
    ):
        """Test backward compatibility method."""
        with patch.object(storage_service, 'upload_encrypted_document') as mock_upload:
            mock_upload.return_value = {"test": "result"}
            
            result = await storage_service.upload_document(
                file_data=sample_file_data,
                filename="test.pdf",
                user_id=sample_user_id
            )
            
            mock_upload.assert_called_once()
            assert result == {"test": "result"}


class TestImageUpload:
    """Tests for image upload functionality."""
    
    @pytest.mark.asyncio
    async def test_upload_encrypted_image_async(
        self, storage_service, sample_image_bytes, sample_user_id, sample_document_id
    ):
        """Test async encrypted image upload."""
        with patch.object(storage_service, 'upload_encrypted_document') as mock_upload:
            mock_upload.return_value = {"image": "uploaded"}
            
            result = await storage_service.upload_encrypted_image(
                image_data=sample_image_bytes,
                filename="test.jpg",
                user_id=sample_user_id,
                document_id=sample_document_id,
                content_type="image/jpeg"
            )
            
            mock_upload.assert_called_once()
            call_args = mock_upload.call_args[1]
            assert call_args['filename'] == "test.jpg"
            assert call_args['user_id'] == sample_user_id
            assert call_args['document_id'] == sample_document_id
            assert call_args['content_type'] == "image/jpeg"
            assert call_args['metadata']['file_type'] == "image"
    
    def test_upload_encrypted_image_sync(
        self, storage_service, sample_image_bytes, sample_user_id, sample_document_id
    ):
        """Test synchronous encrypted image upload."""
        result = storage_service.upload_encrypted_image_sync(
            image_data=sample_image_bytes,
            filename="test.jpg",
            user_id=sample_user_id,
            document_id=sample_document_id,
            content_type="image/jpeg",
            metadata={"custom": "data"}
        )
        
        storage_service.encryption_service.encrypt_data.assert_called_once_with(sample_image_bytes)
        storage_service.client.put_object.assert_called_once()
        
        assert result['document_id'] == sample_document_id
        assert result['encrypted'] is True
        assert 'object_key' in result
    
    def test_upload_opencv_image(
        self, storage_service, sample_opencv_image, sample_user_id, sample_document_id
    ):
        """Test OpenCV image upload."""
        with patch.object(storage_service, 'upload_encrypted_image_sync') as mock_upload:
            mock_upload.return_value = {"object_key": "test/key.jpg"}
            
            result = storage_service.upload_opencv_image(
                opencv_image=sample_opencv_image,
                filename="page.jpg",
                user_id=sample_user_id,
                document_id=sample_document_id,
                page_num=1
            )
            
            mock_upload.assert_called_once()
            call_args = mock_upload.call_args[1]
            
            assert call_args['user_id'] == sample_user_id
            assert call_args['document_id'] == sample_document_id
            assert call_args['content_type'] == 'image/jpeg'
            assert call_args['metadata']['file_type'] == 'image'
            assert call_args['metadata']['page_num'] == '1'
            
            assert result == "test/key.jpg"
    
    def test_upload_opencv_image_encoding_failure(
        self, storage_service, sample_user_id, sample_document_id
    ):
        """Test OpenCV image upload when encoding fails."""
        # Create an invalid image that cv2.imencode will fail on
        invalid_image = np.array([], dtype=np.uint8)
        
        with patch('cv2.imencode', return_value=(False, None)):
            with pytest.raises(Exception, match="Failed to encode image to JPEG"):
                storage_service.upload_opencv_image(
                    opencv_image=invalid_image,
                    filename="test.jpg",
                    user_id=sample_user_id,
                    document_id=sample_document_id
                )


class TestDownloadOperations:
    """Tests for download and decryption operations."""
    
    @pytest.mark.asyncio
    async def test_download_decrypted_document_success(self, storage_service):
        """Test successful document download and decryption."""
        test_object_key = "users/user-123/documents/doc-456/test.pdf"
        
        # Create temporary files
        with tempfile.NamedTemporaryFile(delete=False, suffix='.decrypted') as decrypted_file:
            decrypted_path = Path(decrypted_file.name)
        
        encrypted_path = decrypted_path.with_suffix('.encrypted')
        encrypted_path.touch()  # Create empty file
        
        # Mock S3 download
        storage_service.client.download_file = Mock()
        
        # Call method
        result = await storage_service.download_decrypted_document(
            object_key=test_object_key,
            local_path=decrypted_path
        )
        
        # Verify calls
        storage_service.client.download_file.assert_called_once_with(
            "test-bucket",
            test_object_key,
            str(encrypted_path)
        )
        
        storage_service.encryption_service.decrypt_file.assert_called_once_with(
            str(encrypted_path),
            str(decrypted_path)
        )
        
        assert result == decrypted_path
        
        # Cleanup
        decrypted_path.unlink(missing_ok=True)
        encrypted_path.unlink(missing_ok=True)
    
    @pytest.mark.asyncio
    async def test_download_decrypted_document_temp_path(self, storage_service):
        """Test download with auto-generated temp path."""
        test_object_key = "users/user-123/documents/doc-456/test.pdf"
        
        # Mock download and decryption
        storage_service.client.download_file = Mock()
        storage_service.encryption_service.decrypt_file = Mock()
        
        # Mock tempfile.mktemp to return a predictable path
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir) / "temp.decrypted"
            
            with patch('tempfile.mktemp', return_value=str(temp_path)):
                result = await storage_service.download_decrypted_document(
                    object_key=test_object_key
                )
                
                assert result == temp_path

    @pytest.mark.asyncio
    async def test_download_decrypted_document_s3_failure(self, storage_service):
        """Test download when S3 operation fails."""
        test_object_key = "test/key.pdf"

        storage_service.client.download_file.side_effect = ClientError(
            {'Error': {'Code': 'NoSuchKey'}},
            'DownloadFile'
        )

        with pytest.raises(ClientError) as exc_info:
            await storage_service.download_decrypted_document(test_object_key)

        # Verify it's the right ClientError
        assert exc_info.value.response['Error']['Code'] == 'NoSuchKey'
        assert 'DownloadFile' in str(exc_info.value)
    
    def test_download_decrypted_document_sync(self, storage_service):
        """Test synchronous document download."""
        test_object_key = "users/user-123/documents/doc-456/test.pdf"
        test_local_path = Path("/tmp/test.pdf")
        
        # Mock the download process
        with patch.object(storage_service, 'client') as mock_client:
            mock_client.download_file = Mock()
            
            # Mock encryption service
            with patch.object(storage_service.encryption_service, 'decrypt_file'):
                result = storage_service.download_decrypted_document_sync(
                    object_key=test_object_key,
                    local_path=test_local_path
                )
                
                assert result == test_local_path

    @pytest.mark.asyncio
    async def test_download_to_temp(self, storage_service):
        """Test download_to_temp convenience method."""
        test_object_key = "test/key.pdf"

        with patch.object(storage_service, 'download_decrypted_document') as mock_download:
            mock_download.return_value = Path("/tmp/temp.pdf")

            result = await storage_service.download_to_temp(test_object_key)

            # Just check it was called with the object_key
            mock_download.assert_called_once_with(test_object_key)

            assert result == Path("/tmp/temp.pdf")


class TestPresignedUrlGeneration:
    """Tests for presigned URL generation."""
    
    @pytest.mark.asyncio
    async def test_generate_presigned_url_encrypted(self, storage_service):
        """Test presigned URL generation for encrypted files."""
        test_object_key = "users/user-123/documents/doc-456/encrypted.pdf"
        
        # Mock head_object to indicate encrypted file
        storage_service.client.head_object.return_value = {
            'Metadata': {'encrypted': 'true'}
        }
        
        # Mock download and upload
        with patch.object(storage_service, 'download_decrypted_document') as mock_download:
            temp_path = Path("/tmp/temp.pdf")
            temp_path.touch()
            mock_download.return_value = temp_path
            
            # Mock presigned URL generation
            storage_service.client.generate_presigned_url.return_value = "https://presigned.url"
            
            result = await storage_service.generate_presigned_url(test_object_key)
            
            # Verify the file was downloaded and decrypted
            mock_download.assert_called_once_with(test_object_key)
            
            # Verify a temporary file was uploaded
            storage_service.client.upload_fileobj.assert_called_once()
            
            # Verify cleanup thread was started (simplified test)
            assert result == "https://presigned.url"
            
            # Cleanup
            temp_path.unlink(missing_ok=True)
    
    @pytest.mark.asyncio
    async def test_generate_presigned_url_unencrypted(self, storage_service):
        """Test presigned URL generation for unencrypted files."""
        test_object_key = "users/user-123/documents/doc-456/normal.pdf"
        
        # Mock head_object to indicate unencrypted file
        storage_service.client.head_object.return_value = {
            'Metadata': {}
        }
        
        storage_service.client.generate_presigned_url.return_value = "https://direct.url"
        
        result = await storage_service.generate_presigned_url(test_object_key, expiry=1800)
        
        storage_service.client.generate_presigned_url.assert_called_once_with(
            'get_object',
            Params={
                'Bucket': 'test-bucket',
                'Key': test_object_key
            },
            ExpiresIn=1800
        )
        
        assert result == "https://direct.url"
    
    @pytest.mark.asyncio
    async def test_generate_presigned_url_head_object_fails(self, storage_service):
        """Test presigned URL when head_object fails."""
        test_object_key = "test/key.pdf"
        
        storage_service.client.head_object.side_effect = ClientError(
            {'Error': {'Code': '404'}},
            'HeadObject'
        )
        
        storage_service.client.generate_presigned_url.return_value = "https://url.com"
        
        result = await storage_service.generate_presigned_url(test_object_key)
        
        # Should treat as unencrypted and generate direct URL
        assert result == "https://url.com"


class TestBackwardCompatibility:
    """Tests for backward compatibility methods."""

    def test_upload_file(self, storage_service, tmp_path):
        """Test backward compatible upload_file method."""
        # Create a test file
        test_file = tmp_path / "test.txt"
        test_file.write_text("test content")

        test_object_key = "users/user-123/documents/doc-456/test.txt"

        with patch.object(storage_service, 'upload_encrypted_image_sync') as mock_upload:
            mock_upload.return_value = {"object_key": "new/key.txt"}

            result = storage_service.upload_file(test_file, test_object_key)

            mock_upload.assert_called_once()
            call_args = mock_upload.call_args[1]

            assert call_args['filename'] == "test.txt"

            # Extract and verify the image_data
            call_data = call_args['image_data']
            assert call_data is not None
            assert len(call_data) > 0

            assert result == "new/key.txt"
    
    def test_download_file(self, storage_service):
        """Test backward compatible download_file method."""
        test_object_key = "test/key.pdf"
        test_local_path = Path("/tmp/download.pdf")
        
        with patch.object(storage_service, 'download_decrypted_document_sync') as mock_download:
            mock_download.return_value = test_local_path
            
            result = storage_service.download_file(test_object_key, test_local_path)
            
            mock_download.assert_called_once_with(test_object_key, test_local_path)
            assert result == test_local_path


class TestListAndMoveOperations:
    """Tests for list and move operations."""
    
    @pytest.mark.asyncio
    async def test_list_user_documents(self, storage_service, sample_user_id):
        """Test listing user documents."""
        # Mock S3 response
        mock_response = {
            'Contents': [
                {
                    'Key': f'users/{sample_user_id}/documents/doc1.pdf',
                    'Size': 1024,
                    'LastModified': datetime.now(timezone.utc)
                },
                {
                    'Key': f'users/{sample_user_id}/documents/doc2.pdf',
                    'Size': 2048,
                    'LastModified': datetime.now(timezone.utc)
                }
            ]
        }
        
        storage_service.client.list_objects_v2.return_value = mock_response
        
        # Mock presigned URL generation
        with patch.object(storage_service, 'generate_presigned_url') as mock_url:
            mock_url.side_effect = ["https://url1.com", "https://url2.com"]
            
            result = await storage_service.list_user_documents(sample_user_id)
            
            storage_service.client.list_objects_v2.assert_called_once_with(
                Bucket='test-bucket',
                Prefix=f'users/{sample_user_id}/documents/'
            )
            
            assert len(result) == 2
            assert result[0]['key'] == f'users/{sample_user_id}/documents/doc1.pdf'
            assert result[0]['url'] == "https://url1.com"
            assert result[1]['size'] == 2048
    
    @pytest.mark.asyncio
    async def test_list_user_documents_with_subprefix(self, storage_service, sample_user_id):
        """Test listing user documents with subprefix."""
        storage_service.client.list_objects_v2.return_value = {'Contents': []}
        
        await storage_service.list_user_documents(sample_user_id, "2024/")
        
        storage_service.client.list_objects_v2.assert_called_once_with(
            Bucket='test-bucket',
            Prefix=f'users/{sample_user_id}/documents/2024/'
        )
    
    @pytest.mark.asyncio
    async def test_move_to_processed(self, storage_service, sample_document_id):
        """Test moving files to processed directory."""
        source_key = "users/user-123/raw/doc-456/original.pdf"
        
        with patch.object(storage_service, 'parse_object_key') as mock_parse:
            mock_parse.return_value = {"user_id": "user-123"}
            
            with patch.object(storage_service, '_generate_user_aware_path') as mock_generate:
                mock_generate.return_value = "users/user-123/processed/doc-456/processed.pdf"
                
                result = await storage_service.move_to_processed(
                    source_key=source_key,
                    document_id=sample_document_id,
                    filename="processed.pdf"
                )
                
                mock_generate.assert_called_once_with(
                    user_id="user-123",
                    document_id=sample_document_id,
                    filename="processed.pdf",
                    file_type="processed"
                )
                
                storage_service.client.copy.assert_called_once_with(
                    {'Bucket': 'test-bucket', 'Key': source_key},
                    'test-bucket',
                    "users/user-123/processed/doc-456/processed.pdf"
                )
                
                assert result == "users/user-123/processed/doc-456/processed.pdf"


class TestHealthCheck:
    """Tests for health check functionality."""
    
    @pytest.mark.asyncio
    async def test_health_check_success(self, storage_service):
        """Test successful health check."""
        # Mock all operations
        with patch.object(storage_service, 'upload_encrypted_document') as mock_upload:
            mock_upload.return_value = {"object_key": "test/key.txt"}
            
            with patch.object(storage_service, 'download_decrypted_document') as mock_download:
                temp_file = Path("/tmp/test.txt")
                temp_file.touch()
                mock_download.return_value = temp_file
                
                with patch('builtins.open', Mock(return_value=Mock(
                    __enter__=Mock(return_value=Mock(read=Mock(return_value=b"Health check content"))),
                    __exit__=Mock()
                ))):
                    result = await storage_service.health_check()
                    
                    assert result['healthy'] is True
                    assert result['encryption_working'] is True
                    assert 'operations_tested' in result
                    
                    # Cleanup
                    temp_file.unlink(missing_ok=True)
    
    @pytest.mark.asyncio
    async def test_health_check_failure(self, storage_service):
        """Test health check failure."""
        storage_service.client.put_object.side_effect = Exception("S3 Error")
        
        result = await storage_service.health_check()
        
        assert result['healthy'] is False
        assert 'failed' in result['message'].lower()
        assert 'error' in result


class TestConcurrentOperations:
    """Tests for concurrent/thread-safe operations."""
    
    @pytest.mark.asyncio
    async def test_concurrent_uploads(self, storage_service, sample_user_id):
        """Test multiple concurrent uploads."""
        import asyncio
        
        async def upload_task(task_id):
            file_data = io.BytesIO(f"content_{task_id}".encode())
            return await storage_service.upload_encrypted_document(
                file_data=file_data,
                filename=f"doc_{task_id}.txt",
                user_id=sample_user_id,
                document_id=f"doc_{task_id}"
            )
        
        # Run multiple uploads concurrently
        tasks = [upload_task(i) for i in range(5)]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # All should succeed
        assert all(not isinstance(r, Exception) for r in results)
        assert len(results) == 5
        
        # Verify each got a unique document_id
        doc_ids = [r['document_id'] for r in results]
        assert len(set(doc_ids)) == 5


class TestErrorHandling:
    """Tests for error handling and edge cases."""
    
    @pytest.mark.asyncio
    async def test_upload_empty_file(self, storage_service, sample_user_id):
        """Test uploading empty file."""
        empty_file = io.BytesIO(b"")
        
        result = await storage_service.upload_encrypted_document(
            file_data=empty_file,
            filename="empty.pdf",
            user_id=sample_user_id
        )
        
        assert result['encrypted'] is True
        storage_service.encryption_service.encrypt_data.assert_called_once_with(b"")

    def test_download_nonexistent_key(self, storage_service):
        """Test downloading non-existent object."""
        storage_service.client.download_file.side_effect = ClientError(
            {'Error': {'Code': 'NoSuchKey'}},
            'DownloadFile'
        )

        with pytest.raises(ClientError):
            storage_service.download_decrypted_document_sync(
                object_key="nonexistent/key",
                local_path=Path("/tmp/test.pdf")
            )

    def test_upload_file_nonexistent_local(self, storage_service):
        """Test uploading non-existent local file."""
        with pytest.raises(OSError):  # FileNotFoundError is a subclass of OSError
            storage_service.upload_file(
                local_path=Path("/nonexistent/file.pdf"),
                object_key="test/key.pdf"
            )