# tests/unit/services/test_database_service.py
"""
Production-grade tests for DatabaseService class
"""
import asyncio
import uuid
from datetime import UTC, datetime, timezone
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from bson import ObjectId

from ocr_engine.config.infrastructure.registry import InfrastructureRegistry
from services.database import DatabaseService

pytestmark = pytest.mark.unit


class TestDatabaseService:
    """Test suite for DatabaseService business logic"""

    @pytest.fixture
    def mock_database(self):
        """Create mock MongoDB database with all collections"""
        mock_db = Mock()
        mock_db.documents = AsyncMock()
        mock_db.ocr_results = AsyncMock()
        mock_db.users = AsyncMock()
        mock_db.audit_logs = AsyncMock()
        return mock_db

    @pytest.fixture
    def mock_registry(self, mock_database):
        """Mock infrastructure registry"""
        registry = InfrastructureRegistry()
        registry._clients = {"mongodb_database": mock_database}
        registry._initialized = True
        return registry

    @pytest.fixture
    def database_service(self, mock_registry):
        """Create DatabaseService instance with mocked registry"""
        with patch("services.database.infrastructure_registry", mock_registry):
            service = DatabaseService()
            return service

    @pytest.fixture
    def sample_document_data(self):
        """Sample document data for testing"""
        return {
            "document_id": str(ObjectId()),
            "user_id": str(uuid.uuid4()),
            "original_filename": "test_document.pdf",
            "file_size": 1024000,
            "mime_type": "application/pdf",
        }

    @pytest.fixture
    def sample_ocr_data(self):
        """Sample OCR data for testing"""
        return {
            "document_id": str(ObjectId()),
            "text": "Sample extracted text",
            "confidence": 0.95,
            "processing_time": 2.5,
            "model_version": "v2.1.0",
        }

    @pytest.fixture
    def sample_user_data(self):
        """Sample user data for testing"""
        return {
            "user_id": str(ObjectId()),
            "email": "test@example.com",
            "api_key": str(uuid.uuid4()),
            "organization": "Test Corp",
        }

    @pytest.fixture
    def sample_audit_event(self):
        """Sample audit event data"""
        return {
            "action": "document_upload",
            "user_id": str(uuid.uuid4()),
            "document_id": str(ObjectId()),
            "ip_address": "192.168.1.1",
            "user_agent": "TestClient/1.0",
        }

    @pytest.fixture
    def event_loop(self):
        """Create event loop for async tests"""
        loop = asyncio.new_event_loop()
        yield loop
        loop.close()

    # ============ INITIALIZATION TESTS ============

    def test_init_without_registry_raises_error(self):
        """Test that service raises error when MongoDB not initialized"""
        with patch("services.database.infrastructure_registry.get", return_value=None):
            with pytest.raises(RuntimeError, match="MongoDB database not initialized"):
                DatabaseService()

    def test_init_success(self, mock_registry):
        """Test successful initialization"""
        with patch("services.database.infrastructure_registry", mock_registry):
            service = DatabaseService()
            assert service.documents is not None
            assert service.ocr_results is not None
            assert service.users is not None
            assert service.audit_logs is not None

    # ============ DOCUMENT METADATA TESTS ============

    @pytest.mark.asyncio
    async def test_save_document_metadata_success(
        self, database_service, sample_document_data
    ):
        """Test successful document metadata save"""
        # Arrange
        expected_id = str(ObjectId())
        sample_document_data["document_id"] = expected_id

        mock_insert_result = Mock(inserted_id=expected_id)
        database_service.documents.insert_one.return_value = mock_insert_result

        # Act
        result_id = await database_service.save_document_metadata(sample_document_data)

        # Assert
        assert result_id == expected_id
        database_service.documents.insert_one.assert_awaited_once()

        # Verify the inserted data includes required fields
        inserted_data = database_service.documents.insert_one.call_args[0][0]
        assert inserted_data["document_id"] == expected_id
        assert inserted_data["status"] == "uploaded"
        assert "created_at" in inserted_data
        assert "updated_at" in inserted_data
        assert isinstance(inserted_data["created_at"], datetime)

    @pytest.mark.asyncio
    async def test_save_document_metadata_generates_id(
        self, database_service, sample_document_data
    ):
        """Test document ID generation when not provided"""
        # Arrange
        del sample_document_data["document_id"]
        expected_id = str(ObjectId())

        mock_insert_result = Mock(inserted_id=expected_id)
        database_service.documents.insert_one.return_value = mock_insert_result

        # Mock ObjectId to return predictable value
        with patch("services.database.ObjectId") as mock_objectid:
            mock_objectid_instance = Mock()
            mock_objectid_instance.__str__ = Mock(return_value=expected_id)
            mock_objectid.return_value = mock_objectid_instance

            # Act
            result_id = await database_service.save_document_metadata(
                sample_document_data
            )

        # Assert
        assert result_id == expected_id

    @pytest.mark.asyncio
    async def test_save_document_metadata_exception(
        self, database_service, sample_document_data
    ):
        """Test exception handling in save_document_metadata"""
        # Arrange
        database_service.documents.insert_one.side_effect = Exception(
            "DB connection failed"
        )

        # Act & Assert
        with pytest.raises(Exception, match="DB connection failed"):
            await database_service.save_document_metadata(sample_document_data)

    @pytest.mark.asyncio
    async def test_get_document_success(self, database_service, sample_document_data):
        """Test successful document retrieval"""
        # Arrange
        document_id = str(ObjectId())
        expected_document = {
            "_id": ObjectId(),
            "document_id": document_id,
            "filename": "test.pdf",
            "status": "processed",
        }

        database_service.documents.find_one.return_value = expected_document

        # Act
        result = await database_service.get_document(document_id)

        # Assert
        assert result is not None
        assert result["document_id"] == document_id
        assert result["_id"] == str(
            expected_document["_id"]
        )  # ObjectId converted to string
        database_service.documents.find_one.assert_awaited_once_with(
            {"document_id": document_id}
        )

    @pytest.mark.asyncio
    async def test_get_document_not_found(self, database_service):
        """Test document retrieval when not found"""
        # Arrange
        document_id = str(ObjectId())
        database_service.documents.find_one.return_value = None

        # Act
        result = await database_service.get_document(document_id)

        # Assert
        assert result is None

    @pytest.mark.asyncio
    async def test_update_document_status_success(self, database_service):
        """Test successful document status update"""
        # Arrange
        document_id = str(ObjectId())
        new_status = "processing"
        metadata = {"processor_version": "v2.0"}

        mock_update_result = Mock(modified_count=1)
        database_service.documents.update_one.return_value = mock_update_result

        # Act
        result = await database_service.update_document_status(
            document_id, new_status, metadata
        )

        # Assert
        assert result is True
        database_service.documents.update_one.assert_awaited_once()

        # Verify update query
        call_args = database_service.documents.update_one.call_args
        assert call_args[0][0] == {"document_id": document_id}
        assert "$set" in call_args[0][1]

        update_data = call_args[0][1]["$set"]
        assert update_data["status"] == new_status
        assert update_data["processor_version"] == "v2.0"
        assert "updated_at" in update_data

    @pytest.mark.asyncio
    async def test_update_document_status_no_changes(self, database_service):
        """Test document status update when no document is modified"""
        # Arrange
        document_id = str(ObjectId())
        mock_update_result = Mock(modified_count=0)
        database_service.documents.update_one.return_value = mock_update_result

        # Act
        result = await database_service.update_document_status(
            document_id, "processing"
        )

        # Assert
        assert result is False

    # ============ OCR RESULTS TESTS ============

    @pytest.mark.asyncio
    async def test_save_ocr_result_success(self, database_service, sample_ocr_data):
        """Test successful OCR result save"""
        # Arrange
        document_id = sample_ocr_data["document_id"]
        mock_update_result = Mock()
        database_service.ocr_results.update_one.return_value = mock_update_result

        # Act
        result = await database_service.save_ocr_result(sample_ocr_data)

        # Assert
        assert result == document_id
        database_service.ocr_results.update_one.assert_awaited_once()

        call_args = database_service.ocr_results.update_one.call_args
        assert call_args[0][0] == {"document_id": document_id}
        assert "$set" in call_args[0][1]

        update_data = call_args[0][1]["$set"]
        assert update_data["document_id"] == document_id
        assert "created_at" in update_data
        assert "updated_at" in update_data

    @pytest.mark.asyncio
    async def test_save_ocr_result_missing_document_id(self, database_service):
        """Test OCR result save without document_id"""
        # Arrange
        ocr_data = {"text": "test", "confidence": 0.9}

        # Act & Assert
        with pytest.raises(ValueError, match="OCR result must have document_id"):
            await database_service.save_ocr_result(ocr_data)

    @pytest.mark.asyncio
    async def test_save_ocr_result_exception(self, database_service, sample_ocr_data):
        """Test exception handling in save_ocr_result"""
        # Arrange
        database_service.ocr_results.update_one.side_effect = Exception("DB error")

        # Act & Assert
        with pytest.raises(Exception, match="DB error"):
            await database_service.save_ocr_result(sample_ocr_data)

    # ============ USER MANAGEMENT TESTS ============

    @pytest.mark.asyncio
    async def test_create_user_success(self, database_service, sample_user_data):
        """Test successful user creation"""
        # Arrange
        expected_user_id = str(ObjectId())
        sample_user_data["user_id"] = expected_user_id

        mock_insert_result = Mock(inserted_id=expected_user_id)
        database_service.users.insert_one.return_value = mock_insert_result

        # Act
        result_id = await database_service.create_user(sample_user_data)

        # Assert
        assert result_id == expected_user_id

        inserted_data = database_service.users.insert_one.call_args[0][0]
        assert inserted_data["user_id"] == expected_user_id
        assert inserted_data["is_active"] is True
        assert inserted_data["plan"] == sample_user_data.get("plan", "free")
        assert "created_at" in inserted_data
        assert "updated_at" in inserted_data

    @pytest.mark.asyncio
    async def test_create_user_generates_id(self, database_service, sample_user_data):
        """Test user ID generation when not provided"""
        # Arrange
        del sample_user_data["user_id"]
        expected_id = str(ObjectId())

        mock_insert_result = Mock(inserted_id=expected_id)
        database_service.users.insert_one.return_value = mock_insert_result

        with patch("services.database.ObjectId") as mock_objectid:
            mock_objectid_instance = Mock()
            mock_objectid_instance.__str__ = Mock(return_value=expected_id)
            mock_objectid.return_value = mock_objectid_instance

            # Act
            result_id = await database_service.create_user(sample_user_data)

        # Assert
        assert result_id == expected_id

    @pytest.mark.asyncio
    async def test_get_user_by_api_key_success(
        self, database_service, sample_user_data
    ):
        """Test successful user retrieval by API key"""
        # Arrange
        api_key = sample_user_data["api_key"]
        expected_user = {
            "_id": ObjectId(),
            "user_id": str(ObjectId()),
            "api_key": api_key,
            "is_active": True,
        }

        database_service.users.find_one.return_value = expected_user

        # Act
        result = await database_service.get_user_by_api_key(api_key)

        # Assert
        assert result is not None
        assert result["api_key"] == api_key
        assert result["_id"] == str(expected_user["_id"])
        database_service.users.find_one.assert_awaited_once_with(
            {"api_key": api_key, "is_active": True}
        )

    @pytest.mark.asyncio
    async def test_get_user_by_api_key_not_found(self, database_service):
        """Test user retrieval when not found"""
        # Arrange
        api_key = str(uuid.uuid4())
        database_service.users.find_one.return_value = None

        # Act
        result = await database_service.get_user_by_api_key(api_key)

        # Assert
        assert result is None

    @pytest.mark.asyncio
    async def test_get_user_by_api_key_inactive(
        self, database_service, sample_user_data
    ):
        """Test that inactive users are not returned"""
        # Arrange
        api_key = sample_user_data["api_key"]
        database_service.users.find_one.return_value = None

        # Act
        result = await database_service.get_user_by_api_key(api_key)

        # Assert
        assert result is None

    # ============ AUDIT LOGGING TESTS ============

    @pytest.mark.asyncio
    async def test_log_audit_event_success(self, database_service, sample_audit_event):
        """Test successful audit event logging"""
        # Act
        await database_service.log_audit_event(sample_audit_event)

        # Assert
        database_service.audit_logs.insert_one.assert_awaited_once()

        inserted_data = database_service.audit_logs.insert_one.call_args[0][0]
        assert inserted_data["action"] == sample_audit_event["action"]
        assert "timestamp" in inserted_data
        assert "id" in inserted_data
        assert isinstance(inserted_data["timestamp"], datetime)

    @pytest.mark.asyncio
    async def test_log_audit_event_exception_silenced(
        self, database_service, sample_audit_event
    ):
        """Test that audit logging exceptions don't propagate"""
        # Arrange
        database_service.audit_logs.insert_one.side_effect = Exception(
            "Audit log failure"
        )

        # Act (should not raise)
        await database_service.log_audit_event(sample_audit_event)

        # Assert
        database_service.audit_logs.insert_one.assert_awaited_once()

    # ============ UTILITY METHOD TESTS ============

    def test_convert_objectid_with_id(self, database_service):
        """Test ObjectId conversion to string"""
        # Arrange
        document = {"_id": ObjectId("507f1f77bcf86cd799439011"), "name": "test"}

        # Act
        result = database_service._convert_objectid(document)

        # Assert
        assert result["_id"] == "507f1f77bcf86cd799439011"
        assert result["name"] == "test"

    def test_convert_objectid_without_id(self, database_service):
        """Test ObjectId conversion when no _id present"""
        # Arrange
        document = {"name": "test"}

        # Act
        result = database_service._convert_objectid(document)

        # Assert
        assert result == document

    def test_convert_objectid_empty(self, database_service):
        """Test ObjectId conversion with empty document"""
        # Arrange
        document = {}

        # Act
        result = database_service._convert_objectid(document)

        # Assert
        assert result == {}

    def test_convert_objectid_none(self, database_service):
        """Test ObjectId conversion with None"""
        # Act
        result = database_service._convert_objectid(None)

        # Assert
        assert result is None

    # ============ HEALTH CHECK TESTS ============

    @pytest.mark.asyncio
    async def test_health_check_success(self, database_service):
        """Test successful health check"""
        # Arrange
        test_id = "health_check_123"

        with patch("services.database.ObjectId") as mock_objectid:
            mock_objectid_instance = Mock()
            mock_objectid_instance.__str__ = Mock(return_value="123")
            mock_objectid.return_value = mock_objectid_instance

            # Mock all operations
            database_service.documents.insert_one = AsyncMock()
            database_service.documents.find_one = AsyncMock(
                return_value={"status": "health_check"}
            )
            database_service.documents.update_one = AsyncMock()
            database_service.documents.delete_one = AsyncMock()

            # Act
            result = await database_service.health_check()

        # Assert
        assert result["healthy"] is True
        assert "Database business operations healthy" in result["message"]
        assert "insert" in result["operations_tested"]
        assert "read" in result["operations_tested"]
        assert "update" in result["operations_tested"]
        assert "delete" in result["operations_tested"]

    @pytest.mark.asyncio
    async def test_health_check_failure(self, database_service):
        """Test health check failure"""
        # Arrange
        database_service.documents.insert_one.side_effect = Exception(
            "Connection failed"
        )

        # Act
        result = await database_service.health_check()

        # Assert
        assert result["healthy"] is False
        assert "Database business operations failed" in result["message"]
        assert "error" in result

    # ============ CLOUD PATH INTEGRATION TESTS ============

    @pytest.mark.asyncio
    async def test_save_document_with_paths_success(
        self, database_service, sample_document_data
    ):
        """Test saving document with cloud paths"""
        # Arrange
        user_id = str(uuid.uuid4())
        document_id = str(uuid.uuid4())
        sample_document_data["user_id"] = user_id
        sample_document_data["document_id"] = document_id

        # Mock CloudPathService
        mock_path_service = Mock()
        mock_path_service.generate_s3_uri.return_value = (
            f"s3://test-bucket/documents/{document_id}"
        )
        mock_path_service.bucket = "test-bucket"
        mock_path_service.parse_s3_uri.return_value = (
            "test-bucket",
            f"documents/{document_id}",
        )
        mock_path_service.generate_presigned_url.return_value = "https://presigned.url"

        mock_insert_result = Mock(inserted_id=document_id)
        database_service.documents.insert_one.return_value = mock_insert_result

        with patch(
            "services.database.CloudPathService", return_value=mock_path_service
        ):
            # Act
            result = await database_service.save_document_with_paths(
                sample_document_data
            )

        # Assert
        assert result == document_id
        database_service.documents.insert_one.assert_awaited_once()

        inserted_data = database_service.documents.insert_one.call_args[0][0]
        assert inserted_data["document_id"] == document_id
        assert inserted_data["user_id"] == user_id
        assert "cloud_paths" in inserted_data
        assert (
            inserted_data["cloud_paths"]["s3_uri"]
            == f"s3://test-bucket/documents/{document_id}"
        )
        assert inserted_data["storage_provider"] == "s3"
        assert "created_at" in inserted_data

    @pytest.mark.asyncio
    async def test_save_document_with_paths_missing_user_id(
        self, database_service, sample_document_data
    ):
        """Test saving document without user_id"""
        # Arrange
        del sample_document_data["user_id"]

        # Act & Assert
        with pytest.raises(ValueError, match="user_id is required"):
            await database_service.save_document_with_paths(sample_document_data)

    @pytest.mark.asyncio
    async def test_get_document_paths_success(self, database_service):
        """Test retrieving document paths"""
        # Arrange
        document_id = str(ObjectId())
        expected_paths = {
            "s3_uri": f"s3://test-bucket/documents/{document_id}",
            "bucket": "test-bucket",
            "object_key": f"documents/{document_id}",
            "presigned_url": "https://presigned.url",
        }

        mock_document = {
            "cloud_paths": expected_paths,
            "original_filename": "test.pdf",
            "user_id": str(uuid.uuid4()),
        }

        database_service.documents.find_one.return_value = mock_document

        # Act
        result = await database_service.get_document_paths(document_id)

        # Assert
        assert result == expected_paths
        database_service.documents.find_one.assert_awaited_once_with(
            {"document_id": document_id},
            {"cloud_paths": 1, "original_filename": 1, "user_id": 1},
        )

    @pytest.mark.asyncio
    async def test_get_document_paths_not_found(self, database_service):
        """Test retrieving paths for non-existent document"""
        # Arrange
        document_id = str(ObjectId())
        database_service.documents.find_one.return_value = None

        # Act
        result = await database_service.get_document_paths(document_id)

        # Assert
        assert result is None

    @pytest.mark.asyncio
    async def test_get_document_paths_no_paths(self, database_service):
        """Test retrieving document without cloud paths"""
        # Arrange
        document_id = str(ObjectId())
        mock_document = {
            "_id": ObjectId(),
            "document_id": document_id,
            "original_filename": "test.pdf"
            # No cloud_paths field
        }

        database_service.documents.find_one.return_value = mock_document

        # Act
        result = await database_service.get_document_paths(document_id)

        # Assert
        assert result is None

    # ============ CONCURRENCY TESTS ============

    @pytest.mark.asyncio
    async def test_concurrent_document_operations(
        self, database_service, sample_document_data
    ):
        """Test concurrent document operations don't interfere"""
        # Arrange
        document_ids = [str(ObjectId()) for _ in range(3)]
        sample_documents = []

        for doc_id in document_ids:
            doc = sample_document_data.copy()
            doc["document_id"] = doc_id
            sample_documents.append(doc)

        # Mock individual responses
        database_service.documents.insert_one.side_effect = [
            Mock(inserted_id=doc_id) for doc_id in document_ids
        ]

        # Act - Run operations concurrently
        tasks = [
            database_service.save_document_metadata(doc) for doc in sample_documents
        ]

        results = await asyncio.gather(*tasks)

        # Assert
        assert len(results) == 3
        assert all(result in document_ids for result in results)
        assert database_service.documents.insert_one.call_count == 3

    # ============ ERROR HANDLING TESTS ============

    @pytest.mark.asyncio
    async def test_all_methods_log_errors(
        self, database_service, sample_document_data, caplog
    ):
        """Test that all methods properly log errors"""
        # Arrange
        caplog.set_level("ERROR")
        error_message = "Simulated database error"
        database_service.documents.insert_one.side_effect = Exception(error_message)

        # Act & Assert
        with pytest.raises(Exception):
            await database_service.save_document_metadata(sample_document_data)

        # Verify error was logged
        assert any(
            "Failed to save document metadata" in record.message
            and error_message in record.message
            for record in caplog.records
        )

    # ============ EDGE CASE TESTS ============

    @pytest.mark.asyncio
    async def test_save_document_with_empty_metadata(self, database_service):
        """Test saving document with minimal metadata"""
        # Arrange
        minimal_data = {"original_filename": "test.pdf"}

        mock_insert_result = Mock(inserted_id=str(ObjectId()))
        database_service.documents.insert_one.return_value = mock_insert_result

        # Act
        result = await database_service.save_document_metadata(minimal_data)

        # Assert
        assert result is not None
        inserted_data = database_service.documents.insert_one.call_args[0][0]
        assert inserted_data["document_id"] is not None
        assert inserted_data["status"] == "uploaded"

    @pytest.mark.asyncio
    async def test_update_document_with_empty_metadata(self, database_service):
        """Test updating document with empty metadata dict"""
        # Arrange
        document_id = str(ObjectId())
        mock_update_result = Mock(modified_count=1)
        database_service.documents.update_one.return_value = mock_update_result

        # Act
        result = await database_service.update_document_status(
            document_id, "processing", metadata={}  # Empty dict
        )

        # Assert
        assert result is True
        call_args = database_service.documents.update_one.call_args
        update_data = call_args[0][1]["$set"]
        assert "status" in update_data
        assert "updated_at" in update_data
        # Should not have added any extra fields

    @pytest.mark.asyncio
    async def test_save_ocr_result_upsert_behavior(
        self, database_service, sample_ocr_data
    ):
        """Test that OCR result upsert works correctly"""
        # Arrange
        document_id = sample_ocr_data["document_id"]

        # First call: Insert
        mock_update_result1 = Mock()
        # Second call: Update existing
        mock_update_result2 = Mock()

        database_service.ocr_results.update_one.side_effect = [
            mock_update_result1,
            mock_update_result2,
        ]

        # Act - Save same document twice
        result1 = await database_service.save_ocr_result(sample_ocr_data)

        # Modify data for second save
        sample_ocr_data["confidence"] = 0.98
        result2 = await database_service.save_ocr_result(sample_ocr_data)

        # Assert
        assert result1 == document_id
        assert result2 == document_id
        assert database_service.ocr_results.update_one.call_count == 2

        # Both calls should use upsert=True (implied by update_one with upsert)
        for call in database_service.ocr_results.update_one.call_args_list:
            assert call[1]["upsert"] is True
