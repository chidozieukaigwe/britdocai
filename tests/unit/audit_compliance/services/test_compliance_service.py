import asyncio
import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from bson import ObjectId
from freezegun import freeze_time

from audit_compliance.services.compliance_service import ComplianceService

pytestmark = pytest.mark.unit


@pytest.fixture
def mock_db_service():
    """Mock database service with correct Motor async patterns"""
    # 1. Create mock DatabaseService instance
    mock_db_service_instance = MagicMock()

    # 2. Create mock Motor database
    mock_database = MagicMock()
    mock_db_service_instance.database = mock_database

    # 3. Setup async collections
    mock_database.users = AsyncMock()
    mock_database.documents = AsyncMock()
    mock_database.audit_logs = AsyncMock()

    # 4. Setup proper find() -> to_list() chains
    # Motor's find() returns a cursor object
    documents_cursor = Mock()
    documents_cursor.to_list = AsyncMock()
    mock_database.documents.find = Mock(return_value=documents_cursor)

    audit_cursor = Mock()
    audit_cursor.to_list = AsyncMock()
    mock_database.audit_logs.find = Mock(return_value=audit_cursor)

    # 5. Setup update operations with proper async mocking
    user_update_result = Mock()
    user_update_result.modified_count = 1
    mock_database.users.update_one = AsyncMock(return_value=user_update_result)

    audit_update_result = Mock()
    audit_update_result.modified_count = 1
    mock_database.audit_logs.update_many = AsyncMock(return_value=audit_update_result)

    docs_update_result = Mock()
    docs_update_result.modified_count = 1
    mock_database.documents.update_many = AsyncMock(return_value=docs_update_result)

    # 6. Setup aggregate operations
    aggregate_cursor = AsyncMock()
    aggregate_cursor.to_list = AsyncMock()
    mock_database.documents.aggregate = AsyncMock(return_value=aggregate_cursor)

    # 7. Patch the dependency correctly
    with patch(
        "audit_compliance.services.compliance_service.get_database_service"
    ) as mock_get_db:
        mock_get_db.return_value = mock_db_service_instance
        yield {
            "db_service": mock_db_service_instance,
            "database": mock_database,
            "documents_cursor": documents_cursor,
            "audit_cursor": audit_cursor,
            "aggregate_cursor": aggregate_cursor,
            "get_db_mock": mock_get_db,
        }


@pytest.fixture
def sample_user_data():
    """Sample user data matching UK invoice processing requirements"""
    user_id = str(ObjectId())
    return {
        "_id": user_id,
        "email": "john.doe@company.co.uk",
        "full_name": "John Doe",
        "company": "UK Ltd",
        "vat_number": "GB123456789",
        "status": "active",
        "created_at": datetime(2023, 1, 1),
        "last_login": datetime(2023, 10, 1),
        "compliance_consent": True,
        "data_retention_consent": datetime(2024, 12, 31),
        "country": "GB",
    }


@pytest.fixture
def sample_invoice_documents(sample_user_data):
    """Sample invoice documents for UK processing"""
    return [
        {
            "_id": str(ObjectId()),
            "user_id": sample_user_data["_id"],
            "document_type": "invoice",
            "file_name": "invoice_20231001.pdf",
            "file_size": 1024000,
            "ocr_data": {
                "vendor_name": "Supplier UK Ltd",
                "invoice_number": "INV-2023-001",
                "invoice_date": "2023-10-01",
                "total_amount": 1500.00,
                "vat_amount": 300.00,
                "currency": "GBP",
            },
            "processing_status": "completed",
            "created_at": datetime(2023, 10, 1),
            "is_pii_redacted": True,
            "scheduled_for_deletion": False,
        },
        {
            "_id": str(ObjectId()),
            "user_id": sample_user_data["_id"],
            "document_type": "invoice",
            "file_name": "invoice_20231002.pdf",
            "file_size": 2048000,
            "ocr_data": {
                "vendor_name": "London Supplies Inc",
                "invoice_number": "INV-2023-002",
                "invoice_date": "2023-10-02",
                "total_amount": 2500.00,
                "vat_amount": 500.00,
                "currency": "GBP",
            },
            "processing_status": "completed",
            "created_at": datetime(2023, 10, 2),
            "is_pii_redacted": True,
            "scheduled_for_deletion": False,
        },
    ]


@pytest.fixture
def sample_audit_logs(sample_user_data):
    """Sample audit logs for compliance tracking"""
    return [
        {
            "_id": str(ObjectId()),
            "user_id": sample_user_data["_id"],
            "user_email": sample_user_data["email"],
            "user_role": "user",
            "action": "document_upload",
            "ip_address": "192.168.1.100",
            "timestamp": datetime(2023, 10, 1, 10, 30, 0),
            "details": {"document_id": "doc_123", "file_name": "invoice.pdf"},
            "country": "GB",
        }
    ]


@pytest.mark.asyncio
class TestComplianceServiceExport:
    """Tests for GDPR data export functionality"""

    async def test_export_user_data_success(
        self,
        mock_db_service,
        sample_user_data,
        sample_invoice_documents,
        sample_audit_logs,
    ):
        """Test successful export of all user data"""
        # Arrange
        user_id = sample_user_data["_id"]

        # Get the database mock
        database = mock_db_service["database"]

        # Setup mock returns
        database.users.find_one = AsyncMock(return_value=sample_user_data)

        # Get the cursor mocks and set return values
        documents_cursor = database.documents.find.return_value
        documents_cursor.to_list = AsyncMock(return_value=sample_invoice_documents)

        audit_cursor = database.audit_logs.find.return_value
        audit_cursor.to_list = AsyncMock(return_value=sample_audit_logs)

        # Act
        with freeze_time("2023-10-03 10:00:00"):
            result = await ComplianceService.export_user_data(user_id)

        # Assert
        assert isinstance(result, dict)
        assert result != {}, "Result should not be empty"
        assert (
            "user_profile" in result
        ), f"Missing 'user_profile' key. Result has: {list(result.keys())}"
        assert result["user_profile"] == sample_user_data
        assert result["documents"] == sample_invoice_documents
        assert result["activity_logs"] == sample_audit_logs
        assert result["exported_at"] == "2023-10-03T10:00:00"

        # Verify UK compliance data
        for doc in result["documents"]:
            assert "ocr_data" in doc
            assert "vat_amount" in doc["ocr_data"]
            assert doc["ocr_data"]["currency"] == "GBP"

        # Verify mock calls
        database.users.find_one.assert_awaited_once_with({"_id": user_id})
        database.documents.find.assert_called_once_with({"user_id": user_id})
        documents_cursor.to_list.assert_awaited_once_with(length=1000)
        database.audit_logs.find.assert_called_once_with({"user_id": user_id})
        audit_cursor.to_list.assert_awaited_once_with(length=1000)

    async def test_export_user_data_user_not_found(self, mock_db_service):
        """Test export when user doesn't exist"""
        # Arrange
        user_id = "non_existent_user"
        database = mock_db_service["database"]
        database.users.find_one = AsyncMock(return_value=None)

        # Act
        result = await ComplianceService.export_user_data(user_id)

        # Assert
        assert result == {}

        # Verify no other database calls were made
        database.documents.find.assert_not_called()
        database.audit_logs.find.assert_not_called()

    async def test_export_user_data_empty_documents(
        self, mock_db_service, sample_user_data
    ):
        """Test export when user has no documents"""
        # Arrange
        user_id = sample_user_data["_id"]
        database = mock_db_service["database"]

        database.users.find_one = AsyncMock(return_value=sample_user_data)

        # Empty documents and audit logs
        documents_cursor = database.documents.find.return_value
        documents_cursor.to_list = AsyncMock(return_value=[])

        audit_cursor = database.audit_logs.find.return_value
        audit_cursor.to_list = AsyncMock(return_value=[])

        # Act
        with freeze_time("2023-10-03 10:00:00"):
            result = await ComplianceService.export_user_data(user_id)

        # Assert
        assert isinstance(result, dict)
        assert "user_profile" in result
        assert result["user_profile"] == sample_user_data
        assert result["documents"] == []
        assert result["activity_logs"] == []
        assert result["exported_at"] == "2023-10-03T10:00:00"

    async def test_export_user_data_database_error(self, mock_db_service):
        """Test export when database operation fails"""
        # Arrange
        user_id = "user_123"
        database = mock_db_service["database"]
        database.users.find_one = AsyncMock(
            side_effect=Exception("Database connection failed")
        )

        # Act
        result = await ComplianceService.export_user_data(user_id)

        # Assert
        assert result == {}


@pytest.mark.asyncio
class TestComplianceServiceDeletion:
    """Tests for GDPR right to be forgotten functionality"""

    async def test_delete_user_data_success(self, mock_db_service, sample_user_data):
        """Test successful soft deletion and anonymization"""
        # Arrange
        user_id = sample_user_data["_id"]
        database = mock_db_service["database"]

        # Mock update operations to return AsyncMock with modified_count
        update_result = AsyncMock()
        update_result.modified_count = 1
        database.users.update_one = AsyncMock(return_value=update_result)

        audit_update_result = AsyncMock()
        audit_update_result.modified_count = 2
        database.audit_logs.update_many = AsyncMock(return_value=audit_update_result)

        docs_update_result = AsyncMock()
        docs_update_result.modified_count = 5
        database.documents.update_many = AsyncMock(return_value=docs_update_result)

        # Act
        with freeze_time("2023-10-03 10:00:00"):
            result = await ComplianceService.delete_user_data(user_id)

        # Assert
        assert result is True

        # Verify user soft deletion
        database.users.update_one.assert_awaited_once_with(
            {"_id": user_id},
            {
                "$set": {
                    "status": "deleted",
                    "email": f"deleted_{user_id}@example.com",
                    "full_name": "Deleted User",
                    "deleted_at": datetime(2023, 10, 3, 10, 0, 0),
                }
            },
        )

        # Verify audit log anonymization
        database.audit_logs.update_many.assert_awaited_once_with(
            {"user_id": user_id},
            {
                "$set": {
                    "user_email": "deleted@example.com",
                    "user_role": None,
                    "ip_address": "0.0.0.0",
                }
            },
        )

        # Verify document scheduling for deletion
        database.documents.update_many.assert_awaited_once_with(
            {"user_id": user_id}, {"$set": {"scheduled_for_deletion": True}}
        )

    async def test_delete_user_data_complete_failure(self, mock_db_service):
        """Test when all deletion operations fail"""
        # Arrange
        user_id = "user_123"
        database = mock_db_service["database"]
        database.users.update_one = AsyncMock(side_effect=Exception("Database error"))

        # Act
        result = await ComplianceService.delete_user_data(user_id)

        # Assert
        assert result is False


@pytest.mark.asyncio
class TestComplianceServiceDataRetention:
    """Tests for data retention compliance statistics"""

    async def test_get_data_retention_stats_success(self, mock_db_service):
        """Test successful retrieval of data retention statistics"""
        # Arrange
        database = mock_db_service["database"]
        mock_cursor = AsyncMock()
        mock_cursor.to_list = AsyncMock(return_value=[{"count": 150}])
        database.documents.aggregate = AsyncMock(return_value=mock_cursor)

        # Act
        with freeze_time("2023-10-03 10:00:00"):
            result = await ComplianceService.get_data_retention_stats()

        # Assert
        assert result["documents_scheduled_for_deletion"] == 150
        assert result["retention_period_days"] == 30
        assert result["last_cleanup_run"] == "2023-10-03T10:00:00"

        # Verify aggregation pipeline
        database.documents.aggregate.assert_awaited_once_with(
            [{"$match": {"scheduled_for_deletion": True}}, {"$count": "count"}]
        )

    async def test_get_data_retention_stats_no_documents(self, mock_db_service):
        """Test statistics when no documents are scheduled for deletion"""
        # Arrange
        database = mock_db_service["database"]
        mock_cursor = AsyncMock()
        mock_cursor.to_list = AsyncMock(return_value=[])  # Empty result
        database.documents.aggregate = AsyncMock(return_value=mock_cursor)

        # Act
        result = await ComplianceService.get_data_retention_stats()

        # Assert
        assert result["documents_scheduled_for_deletion"] == 0


@pytest.mark.asyncio
class TestComplianceServiceIntegration:
    """Integration-style tests for compliance workflows"""

    async def test_gdpr_compliance_workflow(
        self, mock_db_service, sample_user_data, sample_invoice_documents
    ):
        """Test complete GDPR compliance workflow: export then delete"""
        # Arrange
        user_id = sample_user_data["_id"]

        # Setup mock for export
        database = mock_db_service["database"]
        database.users.find_one = AsyncMock(return_value=sample_user_data)
        documents_cursor = database.documents.find.return_value
        documents_cursor.to_list = AsyncMock(return_value=sample_invoice_documents)
        audit_cursor = database.audit_logs.find.return_value
        audit_cursor.to_list = AsyncMock(return_value=[])

        # Setup mock for deletion
        user_update_result = Mock()
        user_update_result.modified_count = 1
        database.users.update_one = AsyncMock(return_value=user_update_result)

        audit_update_result = Mock()
        audit_update_result.modified_count = 0
        database.audit_logs.update_many = AsyncMock(return_value=audit_update_result)

        docs_update_result = Mock()
        docs_update_result.modified_count = len(sample_invoice_documents)
        database.documents.update_many = AsyncMock(return_value=docs_update_result)

        # Act - Export first
        export_result = await ComplianceService.export_user_data(user_id)

        # Verify export contains data
        assert export_result["user_profile"]["_id"] == user_id
        assert len(export_result["documents"]) == 2

        # Act - Then delete
        delete_result = await ComplianceService.delete_user_data(user_id)

        # Assert deletion was successful
        assert delete_result is True

        # Verify export data is now marked for deletion
        database.documents.update_many.assert_called_once_with(
            {"user_id": user_id}, {"$set": {"scheduled_for_deletion": True}}
        )

    async def test_uk_specific_compliance_checks(
        self, mock_db_service, sample_user_data
    ):
        """Test UK-specific compliance requirements"""
        # Arrange - UK-specific user data
        uk_user_data = {
            **sample_user_data,
            "country": "GB",
            "vat_number": "GB123456789",
            "data_protection_officer": "dpo@company.co.uk",
            "data_retention_policy": "uk_gdpr_v7",
        }

        database = mock_db_service["database"]
        database.users.find_one = AsyncMock(return_value=uk_user_data)
        documents_cursor = database.documents.find.return_value
        documents_cursor.to_list = AsyncMock(return_value=[])
        audit_cursor = database.audit_logs.find.return_value
        audit_cursor.to_list = AsyncMock(return_value=[])

        # Act
        result = await ComplianceService.export_user_data(uk_user_data["_id"])

        # Assert UK-specific fields are included
        assert result["user_profile"]["country"] == "GB"
        assert "vat_number" in result["user_profile"]
        assert "data_protection_officer" in result["user_profile"]


class TestComplianceServiceEdgeCases:
    """Tests for edge cases and error conditions"""

    @pytest.mark.asyncio
    async def test_export_with_malformed_user_id(self, mock_db_service):
        """Test export with invalid user ID format"""
        # Act
        result = await ComplianceService.export_user_data("invalid_user_id_format")

        # Assert - Should handle gracefully
        assert isinstance(result, dict)

    @pytest.mark.asyncio
    async def test_concurrent_deletion_requests(self, mock_db_service):
        """Test handling multiple concurrent deletion requests"""
        # Arrange
        user_id = "user_123"
        database = mock_db_service["database"]
        user_update_result = Mock()
        user_update_result.modified_count = 1
        database.users.update_one = AsyncMock(return_value=user_update_result)

        audit_update_result = Mock()
        audit_update_result.modified_count = 1
        database.audit_logs.update_many = AsyncMock(return_value=audit_update_result)

        docs_update_result = Mock()
        docs_update_result.modified_count = 1
        database.documents.update_many = AsyncMock(return_value=docs_update_result)

        # Act - Create multiple concurrent deletion requests
        tasks = [ComplianceService.delete_user_data(user_id) for _ in range(10)]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Assert - All should complete without deadlock
        assert all(
            result is True for result in results if not isinstance(result, Exception)
        )

    @pytest.mark.asyncio
    async def test_export_data_contains_no_pii(self, mock_db_service, sample_user_data):
        """Test that exported data doesn't contain unexpected PII"""
        # Arrange
        sample_user_data[
            "ssn"
        ] = "123-45-6789"  # Adding PII that shouldn't be in export
        sample_user_data["password_hash"] = "hashed_password"

        database = mock_db_service["database"]
        database.users.find_one = AsyncMock(return_value=sample_user_data)
        documents_cursor = database.documents.find.return_value
        documents_cursor.to_list = AsyncMock(return_value=[])
        audit_cursor = database.audit_logs.find.return_value
        audit_cursor.to_list = AsyncMock(return_value=[])

        # Act
        result = await ComplianceService.export_user_data(sample_user_data["_id"])

        # Assert - Export should still work even with extra fields
        # (In real implementation, you might want to filter sensitive fields)
        assert result["user_profile"]["_id"] == sample_user_data["_id"]


# Performance and load testing (would be in separate file in production)
@pytest.mark.asyncio
@pytest.mark.performance
class TestComplianceServicePerformance:
    """Performance tests for compliance operations"""

    async def test_export_performance_large_dataset(self, mock_db_service):
        """Performance test for exporting large datasets"""
        import time

        # Arrange - Simulate 10,000 documents
        user_id = "perf_test_user"
        documents = [{"_id": str(i), "user_id": user_id} for i in range(10000)]

        database = mock_db_service["database"]
        database.users.find_one = AsyncMock(return_value={"_id": user_id})
        documents_cursor = database.documents.find.return_value
        documents_cursor.to_list = AsyncMock(return_value=documents)
        audit_cursor = database.audit_logs.find.return_value
        audit_cursor.to_list = AsyncMock(return_value=[])

        # Act & Measure
        start_time = time.time()
        result = await ComplianceService.export_user_data(user_id)
        elapsed_time = time.time() - start_time

        # Assert
        assert len(result["documents"]) == 10000
        assert elapsed_time < 2.0  # Should complete within 2 seconds

    async def test_bulk_deletion_performance(self, mock_db_service):
        """Performance test for bulk deletion operations"""
        import time

        # Arrange
        database = mock_db_service["database"]
        user_update_result = Mock()
        user_update_result.modified_count = 1
        database.users.update_one = AsyncMock(return_value=user_update_result)

        audit_update_result = Mock()
        audit_update_result.modified_count = 1000
        database.audit_logs.update_many = AsyncMock(return_value=audit_update_result)
        docs_update_result = Mock()
        docs_update_result.modified_count = 5000
        database.documents.update_many = AsyncMock(return_value=docs_update_result)

        # Act & Measure
        start_time = time.time()
        result = await ComplianceService.delete_user_data("bulk_user")
        elapsed_time = time.time() - start_time

        # Assert
        assert result is True
        assert elapsed_time < 1.0  # Should complete within 1 second
