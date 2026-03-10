# tests/test_job_manager.py
"""
Production-grade tests for UK Invoice Processing Pipeline Job Manager.
Follows industry best practices: proper mocking, async testing, parameterization,
and comprehensive edge case coverage.
"""
import asyncio
import logging
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from bson import ObjectId
from pymongo.errors import PyMongoError

from orchestrator.job_manager import JobManager
from orchestrator.models.job_models import JobStatus

pytestmark = pytest.mark.unit


@pytest.fixture
def mock_collection():
    """Mock MongoDB collection."""
    collection = AsyncMock()
    collection.insert_one = AsyncMock()
    collection.update_one = AsyncMock()
    collection.find_one = AsyncMock()
    return collection


@pytest.fixture
def job_manager(mock_collection):
    """JobManager instance with mocked collection."""
    return JobManager(mock_collection)


@pytest.fixture
def sample_job_data():
    """Sample job data for testing."""
    return {
        "job_id": "inv_20231215123045_abc123ef",
        "user_id": "user_123",
        "status": JobStatus.PENDING.value,
        "current_step": "initializing",
        "filename": "invoice_001.pdf",
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
        "steps": {},
        "result": None,
        "error": None,
    }


@pytest.fixture
def sample_job_id():
    """Sample job ID."""
    return "inv_20231215123045_abc123ef"


@pytest.fixture
def sample_user_id():
    """Sample user ID."""
    return "user_123"


@pytest.fixture
def sample_filename():
    """Sample filename."""
    return "invoice_001.pdf"


class TestJobManagerInitialization:
    """Tests for JobManager initialization."""

    def test_init_with_valid_collection(self, mock_collection):
        """Should initialize successfully with valid collection."""
        manager = JobManager(mock_collection)
        assert manager.collection == mock_collection

    def test_init_with_none_collection(self):
        """Should initialize with None collection (edge case)."""
        manager = JobManager(None)
        assert manager.collection is None

    def test_init_with_missing_collection_argument(self):
        """Should raise TypeError when collection argument is missing."""
        with pytest.raises(TypeError):
            JobManager()  # pylint: disable=no-value-for-parameter

    @pytest.mark.asyncio
    async def test_init_logs_info_message(self, mock_collection, caplog):
        """Should log initialization info message."""
        with caplog.at_level("INFO"):
            JobManager(mock_collection)
        assert "SimpleJobManager initialized with collection: True" in caplog.text


class TestCreateJob:
    """Tests for create_job method."""

    @pytest.mark.asyncio
    async def test_create_job_success(
        self, job_manager, mock_collection, sample_user_id, sample_filename
    ):
        """Should create job successfully with all required fields."""
        # Execute
        job_id = await job_manager.create_job(sample_user_id, sample_filename)

        # Assert job ID format
        assert job_id.startswith("inv_")
        assert len(job_id.split("_")) == 3

        # Verify MongoDB insertion
        mock_collection.insert_one.assert_called_once()
        call_args = mock_collection.insert_one.call_args[0][0]
        assert call_args["job_id"] == job_id
        assert call_args["user_id"] == sample_user_id
        assert call_args["filename"] == sample_filename
        assert call_args["status"] == JobStatus.PENDING.value
        assert call_args["current_step"] == "initializing"
        assert isinstance(call_args["created_at"], datetime)
        assert isinstance(call_args["updated_at"], datetime)

    @pytest.mark.asyncio
    async def test_create_job_without_filename(self, job_manager, sample_user_id):
        """Should create job successfully without filename."""
        job_id = await job_manager.create_job(sample_user_id)

        call_args = job_manager.collection.insert_one.call_args[0][0]
        assert call_args["filename"] is None
        assert call_args["user_id"] == sample_user_id

    @pytest.mark.asyncio
    async def test_create_job_with_none_collection(self, sample_user_id):
        """Should handle None collection gracefully."""
        manager = JobManager(None)

        with patch("orchestrator.job_manager.logger") as mock_logger:
            job_id = await manager.create_job(sample_user_id)

            # Should generate job ID
            assert job_id.startswith("inv_")

            # Should log warning
            mock_logger.warning.assert_called_once_with(
                f"No MongoDB collection available, job {job_id} not persisted"
            )

    @pytest.mark.asyncio
    async def test_create_job_database_error(self, mock_collection, sample_user_id):
        """Should handle database insertion errors gracefully and still return job ID."""
        # Mock database error
        mock_collection.insert_one.side_effect = PyMongoError("Connection failed")
        manager = JobManager(mock_collection)

        # Should still generate job ID despite DB error
        job_id = await manager.create_job(sample_user_id)

        # Verify job ID was generated
        assert job_id.startswith("inv_")

        # Verify DB was called but failed
        mock_collection.insert_one.assert_called_once()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("user_id", [None, "", "   ", "user_123"])
    async def test_create_job_with_various_user_ids(
        self, job_manager, mock_collection, user_id
    ):
        """Should handle various user ID formats."""
        job_id = await job_manager.create_job(user_id)
        call_args = mock_collection.insert_one.call_args[0][0]
        assert call_args["user_id"] == user_id

    @pytest.mark.asyncio
    async def test_create_job_generates_unique_ids(self, job_manager):
        """Should generate unique job IDs for each call."""
        user_id = "test_user"

        job_ids = set()
        for _ in range(10):
            job_id = await job_manager.create_job(user_id)
            job_ids.add(job_id)

        assert len(job_ids) == 10  # All IDs should be unique


class TestUpdateStatus:
    """Tests for update_status method."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "status,current_step,result,error,expected_fields",
        [
            (
                JobStatus.PROCESSING.value,
                "extraction",
                None,
                None,
                ["status", "current_step"],
            ),
            (
                JobStatus.COMPLETE.value,
                "finalizing",
                {"invoice_id": "123"},
                None,
                ["status", "current_step", "result"],
            ),
            (JobStatus.FAILED.value, None, None, "OCR failed", ["status", "error"]),
            (
                JobStatus.COMPLETE.value,
                None,
                None,
                None,
                ["status", "result"],
            ),  # Should add empty result
        ],
    )
    async def test_update_status_various_scenarios(
        self,
        job_manager,
        mock_collection,
        sample_job_id,
        status,
        current_step,
        result,
        error,
        expected_fields,
    ):
        """Should update status with various scenarios."""
        # Execute
        await job_manager.update_status(
            sample_job_id, status, current_step, result, error
        )

        # Verify update call
        mock_collection.update_one.assert_called_once()

        call_args = mock_collection.update_one.call_args
        assert call_args[0][0] == {"job_id": sample_job_id}

        update_data = call_args[0][1]["$set"]
        assert "updated_at" in update_data
        assert isinstance(update_data["updated_at"], datetime)

        # Verify expected fields
        for field in expected_fields:
            assert field in update_data

    @pytest.mark.asyncio
    async def test_update_status_complete_without_result(
        self, job_manager, mock_collection, sample_job_id
    ):
        """Should add empty result dict when job completes without result."""
        await job_manager.update_status(
            sample_job_id, JobStatus.COMPLETE.value, "finalizing"
        )

        update_data = mock_collection.update_one.call_args[0][1]["$set"]
        assert update_data["result"] == {}

    @pytest.mark.asyncio
    async def test_update_status_with_none_collection(self, sample_job_id):
        """Should handle None collection gracefully."""
        manager = JobManager(None)

        with patch("orchestrator.job_manager.logger") as mock_logger:
            await manager.update_status(sample_job_id, JobStatus.PROCESSING.value)

            mock_logger.warning.assert_called_once_with(
                f"No MongoDB collection available, job {sample_job_id} status not updated"
            )

    @pytest.mark.asyncio
    async def test_update_status_database_error(
        self, mock_collection, sample_job_id, caplog
    ):
        """Should handle database update errors gracefully."""
        mock_collection.update_one.side_effect = PyMongoError("Update failed")
        manager = JobManager(mock_collection)

        # Capture logs
        with caplog.at_level(logging.ERROR):
            await manager.update_status(sample_job_id, JobStatus.PROCESSING.value)

        # Verify DB was called
        mock_collection.update_one.assert_called_once()

        # Verify error was logged
        assert "Failed to update job" in caplog.text
        assert "Update failed" in caplog.text

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "job_id,status",
        [
            (None, JobStatus.PROCESSING.value),
            ("", JobStatus.PROCESSING.value),
            ("invalid_id", "invalid_status"),
        ],
    )
    async def test_update_status_edge_cases(
        self, job_manager, mock_collection, job_id, status
    ):
        """Should handle edge cases for job_id and status."""
        await job_manager.update_status(job_id, status)

        # Should still attempt to update with given parameters
        mock_collection.update_one.assert_called_once()
        call_args = mock_collection.update_one.call_args[0]
        assert call_args[0]["job_id"] == job_id


class TestGetJob:
    """Tests for get_job method."""

    @pytest.mark.asyncio
    async def test_get_job_success(
        self, job_manager, mock_collection, sample_job_data, sample_job_id
    ):
        """Should retrieve job successfully."""
        # Setup mock response with ObjectId
        mock_doc = sample_job_data.copy()
        mock_doc["_id"] = ObjectId()
        mock_collection.find_one.return_value = mock_doc

        # Execute
        result = await job_manager.get_job(sample_job_id)

        # Assert
        mock_collection.find_one.assert_called_once_with({"job_id": sample_job_id})
        assert result is not None
        assert result["job_id"] == sample_job_id
        assert result["_id"] == str(mock_doc["_id"])  # ObjectId converted to string

    @pytest.mark.asyncio
    async def test_get_job_not_found(self, job_manager, mock_collection, sample_job_id):
        """Should return None when job not found."""
        mock_collection.find_one.return_value = None

        result = await job_manager.get_job(sample_job_id)
        assert result is None

    @pytest.mark.asyncio
    async def test_get_job_with_none_collection(self, sample_job_id):
        """Should return None and log warning when collection is None."""
        manager = JobManager(None)

        with patch("orchestrator.job_manager.logger") as mock_logger:
            result = await manager.get_job(sample_job_id)

            assert result is None
            mock_logger.warning.assert_called_once_with(
                f"No MongoDB collection available, cannot get job {sample_job_id}"
            )

    @pytest.mark.asyncio
    async def test_get_job_database_error(self, mock_collection, sample_job_id, caplog):
        """Should handle database query errors gracefully."""
        mock_collection.find_one.side_effect = PyMongoError("Query failed")
        manager = JobManager(mock_collection)

        # Capture logs
        with caplog.at_level(logging.ERROR):
            result = await manager.get_job(sample_job_id)

        # Should return None on error
        assert result is None

        # Verify error was logged
        assert "Failed to get job" in caplog.text
        assert "Query failed" in caplog.text

    @pytest.mark.asyncio
    @pytest.mark.parametrize("job_id", [None, "", "   "])
    async def test_get_job_with_invalid_ids(self, job_manager, mock_collection, job_id):
        """Should handle invalid job IDs."""
        result = await job_manager.get_job(job_id)
        mock_collection.find_one.assert_called_once_with({"job_id": job_id})
        # Should not crash, but let MongoDB handle the query

    @pytest.mark.asyncio
    async def test_get_job_preserves_all_fields(
        self, job_manager, mock_collection, sample_job_data
    ):
        """Should preserve all job fields including None values."""
        mock_doc = sample_job_data.copy()
        mock_doc["_id"] = ObjectId()
        mock_doc["result"] = None  # Explicitly None
        mock_doc["error"] = None  # Explicitly None
        mock_doc["steps"] = {}  # Empty dict

        mock_collection.find_one.return_value = mock_doc

        result = await job_manager.get_job("test_job")

        assert result["result"] is None
        assert result["error"] is None
        assert result["steps"] == {}


class TestJobManagerIntegration:
    """Integration-style tests for JobManager workflows."""

    @pytest.mark.asyncio
    async def test_full_job_lifecycle(
        self, job_manager, mock_collection, sample_user_id, sample_filename
    ):
        """Test complete job lifecycle from creation to completion."""
        # 1. Create job
        job_id = await job_manager.create_job(sample_user_id, sample_filename)
        assert job_id is not None

        # Verify initial state
        mock_collection.insert_one.assert_called_once()
        insert_data = mock_collection.insert_one.call_args[0][0]
        assert insert_data["status"] == JobStatus.PENDING.value

        # 2. Update to processing
        await job_manager.update_status(
            job_id, JobStatus.PROCESSING.value, "document_analysis"
        )

        # 3. Update to complete with result
        result_data = {
            "invoice_number": "INV-2023-001",
            "total_amount": 1250.50,
            "vendor": "Test Vendor Ltd",
            "date": "2023-12-15",
        }
        await job_manager.update_status(
            job_id, JobStatus.COMPLETE.value, "finalizing", result_data
        )

        # 4. Retrieve job
        mock_response = {
            "_id": ObjectId(),
            "job_id": job_id,
            "user_id": sample_user_id,
            "status": JobStatus.COMPLETE.value,
            "current_step": "finalizing",
            "filename": sample_filename,
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "steps": {},
            "result": result_data,
            "error": None,
        }
        mock_collection.find_one.return_value = mock_response

        retrieved_job = await job_manager.get_job(job_id)

        assert retrieved_job is not None
        assert retrieved_job["status"] == JobStatus.COMPLETE.value
        assert retrieved_job["result"] == result_data

    @pytest.mark.asyncio
    async def test_failed_job_workflow(
        self, job_manager, mock_collection, sample_user_id
    ):
        """Test job failure workflow."""
        job_id = await job_manager.create_job(sample_user_id)

        # Simulate processing failure
        await job_manager.update_status(
            job_id, JobStatus.FAILED.value, "ocr_processing", error="OCR engine timeout"
        )

        update_data = mock_collection.update_one.call_args[0][1]["$set"]
        assert update_data["status"] == JobStatus.FAILED.value
        assert update_data["error"] == "OCR engine timeout"


class TestConcurrentOperations:
    """Tests for concurrent job operations."""

    @pytest.mark.asyncio
    async def test_concurrent_job_creations(self, mock_collection):
        """Should handle concurrent job creation requests."""
        manager = JobManager(mock_collection)

        # Create multiple jobs concurrently
        num_jobs = 5
        tasks = [
            manager.create_job(f"user_{i}", f"invoice_{i}.pdf") for i in range(num_jobs)
        ]

        job_ids = await asyncio.gather(*tasks)

        # Verify all jobs created with unique IDs
        assert len(set(job_ids)) == num_jobs
        assert mock_collection.insert_one.call_count == num_jobs

    @pytest.mark.asyncio
    async def test_concurrent_status_updates(
        self, job_manager, mock_collection, sample_job_id
    ):
        """Should handle concurrent status updates for same job."""
        # Simulate concurrent updates from different pipeline steps
        updates = [
            (JobStatus.PROCESSING.value, "document_classification"),
            (JobStatus.PROCESSING.value, "data_extraction"),
            (JobStatus.PROCESSING.value, "validation"),
        ]

        tasks = [
            job_manager.update_status(sample_job_id, status, step)
            for status, step in updates
        ]

        await asyncio.gather(*tasks)

        # Should have multiple update calls
        assert mock_collection.update_one.call_count == len(updates)


class TestLoggingAndMonitoring:
    """Tests for logging and monitoring behavior."""

    @pytest.mark.asyncio
    async def test_create_job_logs_at_info_level(
        self, job_manager, sample_user_id, caplog
    ):
        """Should log job creation at INFO level."""
        with caplog.at_level("INFO"):
            await job_manager.create_job(sample_user_id)

        assert "Created job:" in caplog.text
        assert "for user" in caplog.text

    @pytest.mark.asyncio
    async def test_update_status_logs_at_debug_level(
        self, job_manager, sample_job_id, caplog
    ):
        """Should log status updates at DEBUG level."""
        with caplog.at_level("DEBUG"):
            await job_manager.update_status(sample_job_id, JobStatus.PROCESSING.value)

        assert f"Job {sample_job_id} ->" in caplog.text

    @pytest.mark.asyncio
    async def test_error_logging_on_database_failure(
        self, mock_collection, sample_user_id, caplog
    ):
        """Should log exceptions on database failures."""
        mock_collection.insert_one.side_effect = PyMongoError(
            "Database connection lost"
        )
        manager = JobManager(mock_collection)

        with caplog.at_level("ERROR"):
            await manager.create_job(sample_user_id)

        # Check that the specific error message is logged
        assert "Failed to insert job" in caplog.text
        assert "Database connection lost" in caplog.text
        assert "ERROR" in caplog.text  # Verify ERROR level logging
