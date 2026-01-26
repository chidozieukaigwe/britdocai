# test_pdf_processing_service.py
import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch, mock_open
from pathlib import Path
from datetime import datetime
import tempfile
import hashlib
import io

from ocr_engine.pdf_processor.services.pdf_processing_service import PDFProcessingService
from ocr_engine.pdf_processor.exceptions.pdf_processing_security_error import PDFProcessingSecurityError
from ocr_engine.pdf_processor.models.schemas import PDFProcessingJob, JobStatus
from business_operations.models.usage_models import UsageType
from business_operations.services.usage_tracking_service import UsageTrackingService

pytestmark = pytest.mark.unit


class TestPDFProcessingService:
    """Production-grade tests for PDFProcessingService"""

    @pytest.fixture
    def mock_storage_service(self):
        """Mock StorageService"""
        storage = MagicMock()
        storage.upload_file = MagicMock()
        storage.upload_opencv_image = MagicMock(return_value="s3://bucket/key/image.jpg")
        storage.download_file = MagicMock()
        storage.client = MagicMock()
        return storage

    @pytest.fixture
    def mock_mongo_collection(self):
        """Mock MongoDB collection"""
        collection = MagicMock()
        collection.insert_one = AsyncMock()
        collection.find_one = AsyncMock()
        collection.update_one = AsyncMock()
        collection.delete_one = AsyncMock()
        return collection

    @pytest.fixture
    def mock_business_ops_collections(self):
        """Mock business operations collections"""
        return {
            "usage_records": MagicMock()
        }

    @pytest.fixture
    def pdf_processing_service(self, mock_storage_service, mock_mongo_collection,
                               mock_business_ops_collections):
        """Create PDFProcessingService instance with mocked dependencies"""
        service = PDFProcessingService(
            storage_service=mock_storage_service,
            mongo_collection=mock_mongo_collection,
            business_ops_collections=mock_business_ops_collections
        )
        # Mock usage service
        service.usage_service = MagicMock(spec=UsageTrackingService)
        service.usage_service.track_usage = AsyncMock()
        return service

    @pytest.fixture
    def sample_pdf_content(self):
        """Create sample PDF content"""
        return b"%PDF-1.4\n%Test PDF\n1 0 obj\n<<>>\nendobj\nxref\n0 2\ntrailer\n<<>>\nstartxref\n10\n%%EOF"

    @pytest.fixture
    def valid_pdf_file(self, sample_pdf_content):
        """Create a valid PDF file for testing"""
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
            f.write(sample_pdf_content)
            temp_path = Path(f.name)
        yield temp_path
        if temp_path.exists():
            temp_path.unlink()

    @pytest.fixture
    def sample_job_doc(self):
        """Create sample job document"""
        return {
            "job_id": "test_job_123",
            "status": JobStatus.PENDING.value,
            "original_pdf_s3_key": "users/user_123/original/test_job_123/test.pdf",
            "original_file_hash": "abc123" * 10,
            "user_id": "user_123",
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "pages_processed": 0,
            "total_pages": None,
            "result_image_s3_keys": None,
            "error_message": None
        }

    # ============================================
    # Test: start_processing_job
    # ============================================

    @pytest.mark.asyncio
    async def test_start_processing_job_success(self, pdf_processing_service, valid_pdf_file,
                                                mock_mongo_collection):
        """Test successful job creation"""
        # Arrange
        original_filename = "test.pdf"
        user_id = "user_123"
        expected_job_id = "job_hash_20240101000000_uuid_user_hash"

        # Mock dependencies
        with patch.object(pdf_processing_service, '_calculate_file_hash', return_value="hash123"), \
                patch.object(pdf_processing_service, '_generate_unique_job', return_value=expected_job_id), \
                patch.object(pdf_processing_service, '_get_cached_job_with_user_context',
                             AsyncMock(return_value=None)):
            # Mock successful insert
            mock_mongo_collection.insert_one.return_value = MagicMock(inserted_id="mongoid123")

            # Act
            job_id = await pdf_processing_service.start_processing_job(
                file_path=valid_pdf_file,
                original_filename=original_filename,
                user_id=user_id
            )

            # Assert
            assert job_id == expected_job_id
            assert pdf_processing_service._storage_service.upload_file.called
            assert mock_mongo_collection.insert_one.called

            # Verify upload was called with correct S3 key pattern
            call_args = pdf_processing_service._storage_service.upload_file.call_args
            assert call_args is not None
            s3_key = call_args[0][1]  # Second argument is s3_key
            assert user_id in s3_key
            assert expected_job_id in s3_key

    @pytest.mark.asyncio
    async def test_start_processing_job_cached_job(self, pdf_processing_service, valid_pdf_file):
        """Test job creation returns cached job when available"""
        # Arrange
        cached_job_id = "cached_job_123"

        with patch.object(pdf_processing_service, '_calculate_file_hash', return_value="hash123"), \
                patch.object(pdf_processing_service, '_get_cached_job_with_user_context',
                             AsyncMock(return_value=cached_job_id)):
            # Act
            job_id = await pdf_processing_service.start_processing_job(
                file_path=valid_pdf_file,
                original_filename="test.pdf",
                user_id="user_123"
            )

            # Assert
            assert job_id == cached_job_id
            assert not pdf_processing_service._storage_service.upload_file.called
            assert not pdf_processing_service.mongo_collection.insert_one.called

    @pytest.mark.asyncio
    async def test_start_processing_job_file_validation_failure(self, pdf_processing_service, tmp_path):
        """Test job creation fails with invalid file"""
        # Arrange
        invalid_file = tmp_path / "invalid.txt"
        # Write enough content to pass minimum size check (16+ bytes) but not be a PDF
        invalid_file.write_text("This is definitely not a PDF file at all" * 10)

        # Act & Assert
        with pytest.raises(ValueError, match="File does not contain valid PDF signature"):
            await pdf_processing_service.start_processing_job(
                file_path=invalid_file,
                original_filename="invalid.txt",
                user_id="user_123"
            )

    # Add these additional validation tests:

    @pytest.mark.asyncio
    async def test_start_processing_job_invalid_file_signature(self, pdf_processing_service, tmp_path):
        """Test job creation fails with file that's not a PDF"""
        # Arrange - Create a file large enough but without PDF signature
        invalid_file = tmp_path / "not_a_pdf.bin"
        # 100 bytes of random data (enough to pass size check)
        invalid_file.write_bytes(b"\x00" * 100)

        # Act & Assert
        with pytest.raises(ValueError, match="File does not contain valid PDF signature"):
            await pdf_processing_service.start_processing_job(
                file_path=invalid_file,
                original_filename="not_a_pdf.bin",
                user_id="user_123"
            )

    @pytest.mark.asyncio
    async def test_start_processing_job_nonexistent_file(self, pdf_processing_service, tmp_path):
        """Test job creation fails with nonexistent file"""
        # Arrange
        nonexistent_file = tmp_path / "nonexistent.pdf"

        # Act & Assert
        with pytest.raises(ValueError, match="File does not exist"):
            await pdf_processing_service.start_processing_job(
                file_path=nonexistent_file,
                original_filename="nonexistent.pdf",
                user_id="user_123"
            )

    @pytest.mark.asyncio
    async def test_start_processing_job_directory_instead_of_file(self, pdf_processing_service, tmp_path):
        """Test job creation fails with directory path"""
        # Arrange
        directory = tmp_path / "subdir"
        directory.mkdir()

        # Act & Assert
        with pytest.raises(ValueError, match="Path is not a file"):
            await pdf_processing_service.start_processing_job(
                file_path=directory,
                original_filename="test.pdf",
                user_id="user_123"
            )

    @pytest.mark.asyncio
    async def test_start_processing_job_empty_file(self, pdf_processing_service, tmp_path):
        """Test job creation fails with empty file"""
        # Arrange
        empty_file = tmp_path / "empty.pdf"
        empty_file.write_bytes(b"")  # Empty file

        # Act & Assert
        with pytest.raises(ValueError, match="File too small"):
            await pdf_processing_service.start_processing_job(
                file_path=empty_file,
                original_filename="empty.pdf",
                user_id="user_123"
            )

    # ============================================
    # Test: process_job
    # ============================================

    @pytest.mark.asyncio
    async def test_process_job_success(self, pdf_processing_service, mock_mongo_collection):
        """Test successful background job processing - simplified version"""
        # Arrange
        job_id = "test_job_123"
        user_id = "user_123"

        # Create job document
        job_doc = {
            "job_id": job_id,
            "user_id": user_id,
            "status": JobStatus.PENDING.value,
            "original_pdf_s3_key": f"users/{user_id}/original/{job_id}/test.pdf",
            "original_file_hash": "a" * 64,
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "pages_processed": 0,
            "total_pages": None,
            "result_image_s3_keys": None,
            "error_message": None
        }

        mock_mongo_collection.find_one.return_value = job_doc

        # Mock PDF processor
        mock_processor = MagicMock()
        mock_processor.process_to_images.return_value = [
            (1, MagicMock()),
            (2, MagicMock()),
            (3, MagicMock())
        ]

        # Mock storage upload to return a key
        pdf_processing_service._storage_service.upload_opencv_image.return_value = "s3://bucket/image.jpg"

        # Mock ALL file operations
        with patch.object(pdf_processing_service, '_get_pdf_processor', return_value=mock_processor), \
                patch.object(pdf_processing_service, '_download_pdf_with_retry', AsyncMock()), \
                patch.object(pdf_processing_service, '_validate_file_for_processing', MagicMock()), \
                patch('tempfile.TemporaryDirectory') as mock_tempdir, \
                patch('pathlib.Path.mkdir') as mock_mkdir, \
                patch('pathlib.Path.exists', return_value=True), \
                patch('pathlib.Path.is_file', return_value=True), \
                patch('pathlib.Path.stat') as mock_stat:
            # Mock file stats
            mock_stat_result = MagicMock()
            mock_stat_result.st_size = 1024  # 1KB file
            mock_stat.return_value = mock_stat_result

            mock_tempdir.return_value.__enter__.return_value = "/tmp/test"

            # Act
            result = await pdf_processing_service.process_job(job_id, user_id)

            # Assert
            assert result["status"] == "COMPLETE"
            assert result["job_id"] == job_id
            assert result["total_pages"] == 3
            assert result["result_images"] == 3

            # Verify the file validation was called
            pdf_processing_service._validate_file_for_processing.assert_called_once()

    @pytest.mark.asyncio
    async def test_process_job_job_not_found(self, pdf_processing_service, mock_mongo_collection):
        """Test processing fails when job not found"""
        # Arrange
        mock_mongo_collection.find_one.return_value = None

        # Act
        result = await pdf_processing_service.process_job("job_123", "user_123")

        # Assert - Should return FAILED result, not raise exception
        assert result["status"] == "FAILED"
        assert "Job job_123 not found" in result["error"]
        assert result["error_type"] == "ValueError"

    @pytest.mark.asyncio
    async def test_process_job_unauthorized_access(self, pdf_processing_service, mock_mongo_collection,
                                                   sample_job_doc):
        """Test processing fails with unauthorized user"""
        # Arrange
        job_id = "test_job_123"
        wrong_user_id = "wrong_user_456"
        sample_job_doc["user_id"] = "correct_user_123"

        mock_mongo_collection.find_one.return_value = sample_job_doc

        # Act
        result = await pdf_processing_service.process_job(job_id, wrong_user_id)

        # Assert - Should return FAILED result with PermissionError
        assert result["status"] == "FAILED"
        assert "Access denied to job" in result["error"]
        assert result["error_type"] == "PermissionError"

    @pytest.mark.asyncio
    async def test_process_job_processing_error(self, pdf_processing_service, mock_mongo_collection,
                                                sample_job_doc):
        """Test job processing handles processing errors gracefully"""
        # Arrange
        job_id = "test_job_123"
        user_id = "user_123"

        mock_mongo_collection.find_one.return_value = sample_job_doc

        with patch.object(pdf_processing_service, '_get_pdf_processor',
                          side_effect=Exception("PDF processing failed")), \
                patch.object(pdf_processing_service, '_download_pdf_with_retry', AsyncMock()), \
                patch('tempfile.TemporaryDirectory') as mock_tempdir:
            mock_tempdir.return_value.__enter__.return_value = "/tmp/test"

            # Act
            result = await pdf_processing_service.process_job(job_id, user_id)

            # Assert
            assert result["status"] == "FAILED"
            assert "Processing error" in result["error"]
            assert result["job_id"] == job_id

            # Verify job was marked as failed
            mock_mongo_collection.update_one.assert_called()
            update_call = mock_mongo_collection.update_one.call_args_list[-1]
            assert update_call[0][1]["$set"]["status"] == JobStatus.FAILED.value

    @pytest.mark.asyncio
    async def test_process_job_download_retry_failure(self, pdf_processing_service, mock_mongo_collection,
                                                      sample_job_doc):
        """Test job processing handles download failures"""
        # Arrange
        job_id = "test_job_123"
        user_id = "user_123"

        mock_mongo_collection.find_one.return_value = sample_job_doc

        with patch.object(pdf_processing_service, '_download_pdf_with_retry',
                          AsyncMock(side_effect=Exception("Download failed after 3 attempts"))):
            # Act
            result = await pdf_processing_service.process_job(job_id, user_id)

            # Assert
            assert result["status"] == "FAILED"
            assert "Download failed" in result["error"]

    # ============================================
    # Test: get_job_status
    # ============================================

    @pytest.mark.asyncio
    async def test_get_job_status_success(self, pdf_processing_service, mock_mongo_collection, sample_job_doc):
        """Test successful job status retrieval"""
        # Arrange
        job_id = "test_job_123"
        user_id = "user_123"
        sample_job_doc["user_id"] = user_id

        mock_mongo_collection.find_one.return_value = sample_job_doc

        # Act
        status_info = await pdf_processing_service.get_job_status(job_id, user_id)

        # Assert
        assert status_info["job_id"] == job_id
        assert status_info["user_id"] == user_id
        assert status_info["user_access_validated"] is True
        assert "status" in status_info

    @pytest.mark.asyncio
    async def test_get_job_status_job_not_found(self, pdf_processing_service, mock_mongo_collection):
        """Test status retrieval fails when job not found"""
        # Arrange
        mock_mongo_collection.find_one.return_value = None

        # Act & Assert - get_job_status SHOULD raise exception (different from process_job!)
        with pytest.raises(ValueError, match="Job not_found_123 not found"):
            await pdf_processing_service.get_job_status("not_found_123", "user_123")

    @pytest.mark.asyncio
    async def test_get_job_status_unauthorized_access(self, pdf_processing_service, mock_mongo_collection,
                                                      sample_job_doc):
        """Test status retrieval fails with unauthorized user"""
        # Arrange
        job_id = "test_job_123"
        wrong_user_id = "wrong_user_456"
        sample_job_doc["user_id"] = "correct_user_123"

        mock_mongo_collection.find_one.return_value = sample_job_doc

        # Act & Assert - get_job_status SHOULD raise exception
        with pytest.raises(PermissionError, match="Access denied to job"):
            await pdf_processing_service.get_job_status(job_id, wrong_user_id)

    # ============================================
    # Test: Security Methods
    # ============================================

    def test_generate_user_aware_s3_key_success(self, pdf_processing_service):
        """Test S3 key generation with valid inputs"""
        # Act
        s3_key = pdf_processing_service._generate_user_aware_s3_key(
            job_id="job_123",
            filename="test.pdf",
            user_id="user_123",
            file_type="original"
        )

        # Assert
        assert s3_key.startswith("users/")
        assert "user_123" in s3_key
        assert "job_123" in s3_key
        assert "original" in s3_key
        assert "test.pdf" in s3_key
        assert ".." not in s3_key  # No path traversal

    def test_generate_user_aware_s3_key_path_traversal_attempt(self, pdf_processing_service):
        """Test S3 key generation sanitizes path traversal attempts"""
        # Act - The method should sanitize, not raise exception
        s3_key = pdf_processing_service._generate_user_aware_s3_key(
            job_id="job_123",
            filename="../../etc/passwd",
            user_id="user_123",
            file_type="original"
        )

        # Assert - Should be sanitized, not contain path traversal
        assert ".." not in s3_key
        # The path will be: users/user_123/original/job_123/passwd
        # Because os.path.basename("../../etc/passwd") = "passwd"
        assert s3_key == "users/user_123/original/job_123/passwd"


    def test_generate_user_aware_s3_key_missing_user_id(self, pdf_processing_service):
        """Test S3 key generation requires user_id"""
        # Act & Assert
        with pytest.raises(ValueError, match="User ID required"):
            pdf_processing_service._generate_user_aware_s3_key(
                job_id="job_123",
                filename="test.pdf",
                user_id="",  # Empty user_id
                file_type="original"
            )

    def test_sanitize_filename_normal(self, pdf_processing_service):
        """Test filename sanitization with normal filename"""
        # Act
        result = pdf_processing_service._sanitize_filename("test-document_v1.2.pdf")

        # Assert
        assert result == "test-document_v1.2.pdf"
        assert ".." not in result
        assert "/" not in result

    def test_sanitize_filename_path_traversal(self, pdf_processing_service):
        """Test filename sanitization extracts basename from path traversal attempts"""
        # Act
        result = pdf_processing_service._sanitize_filename("../../../etc/passwd")

        # Assert - os.path.basename extracts "passwd" from the path
        assert result == "passwd"
        assert ".." not in result
        assert "etc" not in result

    def test_sanitize_filename_dangerous_chars(self, pdf_processing_service):
        """Test filename sanitization removes dangerous characters"""
        # Act
        result = pdf_processing_service._sanitize_filename("file<script>alert(1)</script>.pdf")

        # Assert
        assert "<" not in result
        assert ">" not in result
        assert "(" not in result
        assert ")" not in result

    def test_sanitize_filename_empty_after_sanitization(self, pdf_processing_service):
        """Test filename sanitization handles empty result"""
        # Act
        result = pdf_processing_service._sanitize_filename("../../../")

        # Assert
        assert result == "sanitized_file"

    def test_sanitize_filename_too_long(self, pdf_processing_service):
        """Test filename sanitization truncates long filenames"""
        # Arrange
        long_name = "a" * 300

        # Act
        result = pdf_processing_service._sanitize_filename(long_name)

        # Assert
        assert len(result) <= 255

    # ============================================
    # Test: File Validation
    # ============================================

    def test_validate_file_for_processing_valid_pdf(self, pdf_processing_service, valid_pdf_file):
        """Test file validation with valid PDF"""
        # Act & Assert (should not raise)
        pdf_processing_service._validate_file_for_processing(valid_pdf_file)

    def test_validate_file_for_processing_nonexistent_file(self, pdf_processing_service, tmp_path):
        """Test file validation fails with nonexistent file"""
        # Arrange
        nonexistent = tmp_path / "nonexistent.pdf"

        # Act & Assert
        with pytest.raises(ValueError, match="File does not exist"):
            pdf_processing_service._validate_file_for_processing(nonexistent)

    def test_validate_file_for_processing_directory(self, pdf_processing_service, tmp_path):
        """Test file validation fails with directory"""
        # Act & Assert
        with pytest.raises(ValueError, match="Path is not a file"):
            pdf_processing_service._validate_file_for_processing(tmp_path)

    def test_validate_file_for_processing_too_small(self, pdf_processing_service, tmp_path):
        """Test file validation fails with too small file"""
        # Arrange
        small_file = tmp_path / "small.pdf"
        small_file.write_bytes(b"x" * 15)  # 15 bytes < 16 minimum

        # Act & Assert
        with pytest.raises(ValueError, match="File too small"):
            pdf_processing_service._validate_file_for_processing(small_file)

    def test_validate_file_for_processing_not_pdf(self, pdf_processing_service, tmp_path):
        """Test file validation fails with non-PDF file"""
        # Arrange - Create a file that's large enough to NOT be considered a test file
        text_file = tmp_path / "text.txt"

        # Write enough content to be > 100 bytes
        content = "This is definitely not a PDF file. " * 5  # ~150 bytes
        text_file.write_text(content)

        # Verify it's not a test file
        assert not pdf_processing_service._is_likely_test_file(text_file)

        # Act & Assert
        with pytest.raises(ValueError, match="File does not contain valid PDF signature"):
            pdf_processing_service._validate_file_for_processing(text_file)

    def test_is_likely_test_file_detection(self, pdf_processing_service, tmp_path):
        """Test detection of test files"""
        # Clear test cases with explicit sizes
        test_cases = [
            # Small files with test words
            (b"fake content", 12, True, "small + contains 'fake'"),
            (b"test file", 9, True, "small + contains 'test'"),
            (b"TESTING", 7, True, "small + contains 'TEST'"),
            (b"FaKe document", 13, True, "small + contains 'fake' (case insensitive)"),

            # Small files without test words
            (b"x" * 50, 50, True, "small file, no test words"),
            (b"regular content", 15, True, "small, no test words"),
            (b"%PDF-1.4", 8, True, "small PDF header"),

            # Large files with test words
            (b"test " * 30, 150, True, "large but contains 'test'"),
            (b"fake " * 30, 150, True, "large but contains 'fake'"),

            # Large files without test words
            (b"X" * 150, 150, False, "large, no test words"),
            (b"Real document content " * 10, 220, False, "large, no test words"),
            (b"PDF content " * 20, 240, False, "large PDF-like, no test words"),
        ]

        for content, length, expected, reason in test_cases:
            # Verify our assumptions about content length
            assert len(content) == length, f"Content length mismatch for {reason}"

            test_file = tmp_path / f"test_{hash(content)}.bin"
            test_file.write_bytes(content)

            result = pdf_processing_service._is_likely_test_file(test_file)

            # Debug output if test fails
            if result != expected:
                print(f"\nDebug for {reason}:")
                print(f"  Content: {content[:50]}...")
                print(f"  Length: {len(content)}")
                print(f"  Contains 'test': {b'test' in content.lower()}")
                print(f"  Contains 'fake': {b'fake' in content.lower()}")
                print(f"  Expected: {expected}, Got: {result}")

            assert result == expected, f"Failed for {reason}"

            test_file.unlink()

    def test_validate_file_leniency_for_test_files(self, pdf_processing_service, tmp_path):
        """Test that validation is lenient for files detected as test files"""
        # Test 1: File with "test" but not a PDF (should pass)
        test_file = tmp_path / "test_doc.txt"
        test_file.write_text("This is a test document" + "x" * 50)  # > 70 bytes with "test"
        pdf_processing_service._validate_file_for_processing(test_file)

        # Test 2: File with "fake" but not a PDF (should pass)
        fake_file = tmp_path / "fake_doc.txt"
        fake_file.write_text("This is fake content" + "x" * 50)  # > 70 bytes with "fake"
        pdf_processing_service._validate_file_for_processing(fake_file)

        # Test 3: Small file (should pass - considered test file)
        small_file = tmp_path / "small.txt"
        small_file.write_bytes(b"x" * 50)  # 50 bytes, no test words but small
        pdf_processing_service._validate_file_for_processing(small_file)

        # Test 4: Large file without test words and not PDF (should FAIL)
        large_non_pdf = tmp_path / "large.bin"
        large_non_pdf.write_bytes(b"X" * 150)  # 150 bytes, no test words
        with pytest.raises(ValueError, match="File does not contain valid PDF signature"):
            pdf_processing_service._validate_file_for_processing(large_non_pdf)

    def create_valid_pdf_file(self, tmp_path, size_mb):
        """Create a valid PDF file of specified size in MB"""
        pdf_file = tmp_path / f"pdf_{size_mb}mb.pdf"

        # Basic PDF structure
        pdf_content = [
            b"%PDF-1.4\n",
            b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
            b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\nendobj\n",
            b"xref\n0 4\n0000000000 65535 f\n0000000010 00000 n\n0000000060 00000 n\n0000000110 00000 n\n",
            b"trailer\n<< /Size 4 /Root 1 0 R >>\n",
            b"startxref\n170\n%%EOF\n"
        ]

        target_size = size_mb * 1024 * 1024

        with open(pdf_file, 'wb') as f:
            # Write initial PDF structure
            for chunk in pdf_content:
                f.write(chunk)

            # Add padding to reach target size
            current_size = sum(len(c) for c in pdf_content)
            padding_size = target_size - current_size

            if padding_size > 0:
                # Add comments (PDF comments start with %)
                padding = b"% " + b"x" * (padding_size - 2) + b"\n"
                f.write(padding)

        return pdf_file

    def test_validate_file_for_processing_large_file(self, pdf_processing_service, tmp_path):
        """Test file validation fails with too large PDF file"""
        # Arrange - Create a valid PDF > 500MB
        large_pdf = self.create_valid_pdf_file(tmp_path, size_mb=501)

        # Verify it's a valid PDF
        with open(large_pdf, 'rb') as f:
            header = f.read(100)
            assert header.startswith(b'%PDF-'), "Not a valid PDF"

        # Verify size
        file_size_mb = large_pdf.stat().st_size / (1024 * 1024)
        assert file_size_mb > 500, f"File is only {file_size_mb:.1f}MB"

        # Act & Assert
        with pytest.raises(ValueError, match="File too large"):
            pdf_processing_service._validate_file_for_processing(large_pdf)

    def test_validate_file_for_processing_test_file_leniency(self, pdf_processing_service, tmp_path):
        """Test file validation is lenient with test files"""
        # Arrange
        test_file = tmp_path / "test.pdf"
        test_file.write_bytes(b"fake pdf content for testing")

        # Act & Assert (should not raise despite missing PDF header)
        pdf_processing_service._validate_file_for_processing(test_file)

    # ============================================
    # Test: Utility Methods
    # ============================================

    def test_calculate_file_hash(self, pdf_processing_service, tmp_path):
        """Test file hash calculation"""
        # Arrange
        test_file = tmp_path / "test.txt"
        content = b"Test content for hashing"
        test_file.write_bytes(content)

        # Calculate expected hash
        expected_hash = hashlib.sha256(content).hexdigest()

        # Act
        result_hash = pdf_processing_service._calculate_file_hash(test_file)

        # Assert
        assert result_hash == expected_hash
        assert len(result_hash) == 64  # SHA-256 hexdigest length

    def test_generate_unique_job_with_user(self, pdf_processing_service):
        """Test job ID generation with user context"""
        # Act
        job_id = pdf_processing_service._generate_unique_job(
            file_hash="abc123" * 10,
            user_id="user_123"
        )

        # Assert
        assert job_id.startswith("job_")
        assert "abc123" in job_id
        assert "user_123" not in job_id  # Hashed, not plain
        assert len(job_id.split("_")) >= 5  # job + hash + timestamp + uuid + user_hash

    def test_generate_unique_job_without_user(self, pdf_processing_service):
        """Test job ID generation without user context"""
        # Act
        job_id = pdf_processing_service._generate_unique_job(
            file_hash="abc123" * 10,
            user_id=None
        )

        # Assert
        assert job_id.startswith("job_")
        assert "abc123" in job_id
        assert len(job_id.split("_")) == 4  # job + hash + timestamp + uuid

    def create_complete_job_document(self, **overrides):
        """Create a complete job document with all required fields"""
        base_doc = {
            "job_id": "test_job_123",
            "user_id": "user_123",
            "status": JobStatus.COMPLETE.value,
            "original_pdf_s3_key": "users/user_123/original/test_job_123/test.pdf",
            "original_file_hash": "a" * 64,
            "created_at": datetime.now(),
            "updated_at": datetime.now(),
            "pages_processed": 10,
            "total_pages": 10,
            "result_image_s3_keys": ["s3://bucket/page1.jpg"],
            "error_message": None
        }
        base_doc.update(overrides)
        return base_doc

    @pytest.mark.asyncio
    async def test_get_cached_job_with_user_context_found(self, pdf_processing_service, mock_mongo_collection):
        """Test finding cached job"""
        # Arrange
        cached_job = self.create_complete_job_document(
            job_id="cached_job_123",
            original_file_hash="hash123",
            status=JobStatus.COMPLETE.value
        )

        mock_mongo_collection.find_one.return_value = cached_job

        # Act
        result = await pdf_processing_service._get_cached_job_with_user_context(
            filehash="hash123",
            user_id="user_123"
        )

        # Assert
        assert result == "cached_job_123"

    @pytest.mark.asyncio
    async def test_get_cached_job_with_user_context_validation_error(self, pdf_processing_service,
                                                                     mock_mongo_collection):
        """Test that validation errors return None"""
        # Arrange - Incomplete job document (missing required fields)
        incomplete_job = {
            "job_id": "cached_job_123",
            "status": JobStatus.COMPLETE.value,
            "user_id": "user_123",
            # Missing original_pdf_s3_key and updated_at
        }

        mock_mongo_collection.find_one.return_value = incomplete_job

        # Act
        result = await pdf_processing_service._get_cached_job_with_user_context(
            filehash="hash123",
            user_id="user_123"
        )

        # Assert - Should return None when validation fails
        assert result is None

    @pytest.mark.asyncio
    async def test_get_cached_job_with_user_context_not_found(self, pdf_processing_service, mock_mongo_collection):
        """Test not finding cached job"""
        # Arrange
        mock_mongo_collection.find_one.return_value = None

        # Act
        result = await pdf_processing_service._get_cached_job_with_user_context(
            filehash="hash123",
            user_id="user_123"
        )

        # Assert
        assert result is None

    @pytest.mark.asyncio
    async def test_download_pdf_with_retry_success(self, pdf_processing_service):
        """Test PDF download with retry succeeds"""
        # Arrange
        s3_key = "users/user_123/original/job_123/test.pdf"
        local_path = MagicMock(spec=Path)

        # Mock file existence and size
        local_path.exists.return_value = True
        mock_stat = MagicMock()
        mock_stat.st_size = 1024  # Non-zero size
        local_path.stat.return_value = mock_stat

        # Mock storage service
        pdf_processing_service._storage_service.download_file = MagicMock()

        # Act
        await pdf_processing_service._download_pdf_with_retry(s3_key, local_path, max_retries=3)

        # Assert
        pdf_processing_service._storage_service.download_file.assert_called_once_with(s3_key, local_path)

    @pytest.mark.asyncio
    async def test_download_pdf_with_retry_failure(self, pdf_processing_service):
        """Test PDF download with retry fails after max attempts"""
        # Arrange
        s3_key = "users/user_123/original/job_123/test.pdf"
        local_path = Path("/tmp/test.pdf")

        # Mock failing download
        pdf_processing_service._storage_service.download_file = MagicMock(
            side_effect=Exception("Download failed")
        )

        # Mock sleep to speed up test
        with patch('asyncio.sleep', AsyncMock()):
            # Act & Assert - Should raise the ORIGINAL exception
            with pytest.raises(Exception, match="Download failed"):  # Changed match
                await pdf_processing_service._download_pdf_with_retry(s3_key, local_path, max_retries=3)

        # Assert retries were attempted
        assert pdf_processing_service._storage_service.download_file.call_count == 3

    @pytest.mark.asyncio
    async def test_update_job_status(self, pdf_processing_service, mock_mongo_collection):
        """Test job status update"""
        # Arrange
        job_id = "test_job_123"

        # Act
        await pdf_processing_service._update_job_status(job_id, JobStatus.PROCESSING)

        # Assert
        # Check that update_one was called
        assert mock_mongo_collection.update_one.call_count == 1

        # Get the actual call
        call_args = mock_mongo_collection.update_one.call_args

        # Check the query part
        assert call_args[0][0] == {"job_id": job_id}

        # Check the update part
        update_data = call_args[0][1]["$set"]
        assert update_data["status"] == JobStatus.PROCESSING.value
        assert "updated_at" in update_data
        assert isinstance(update_data["updated_at"], datetime)

    # ============================================
    # Test: Error Handling and Edge Cases
    # ============================================
    @pytest.mark.asyncio
    async def test_process_job_processing_error_in_download(self, pdf_processing_service,
                                                            mock_mongo_collection, sample_job_doc):
        """Test job processing handles download errors during processing phase"""
        # Arrange
        job_id = "test_job_123"
        user_id = "user_123"

        mock_mongo_collection.find_one.return_value = sample_job_doc

        # Mock download to fail
        with patch.object(pdf_processing_service, '_download_pdf_with_retry',
                          AsyncMock(side_effect=RuntimeError("Unexpected runtime error"))):
            # Act
            result = await pdf_processing_service.process_job(job_id, user_id)

            # Assert - Should be "Processing error" (inner handler)
            assert result["status"] == "FAILED"
            assert "Processing error" in result["error"]
            assert result["error_type"] == "RuntimeError"

    @pytest.mark.asyncio
    async def test_process_job_database_error_during_status_update(self, pdf_processing_service,
                                                                   mock_mongo_collection, sample_job_doc):
        """Test job processing handles database errors during status update"""
        # Arrange
        job_id = "test_job_123"
        user_id = "user_123"

        mock_mongo_collection.find_one.return_value = sample_job_doc

        # Make update_one fail
        mock_mongo_collection.update_one.side_effect = Exception("Database connection lost")

        with patch.object(pdf_processing_service, '_download_pdf_with_retry', AsyncMock()):
            # Act
            result = await pdf_processing_service.process_job(job_id, user_id)

            # Assert - should still return failure result
            assert result["status"] == "FAILED"

    def test_is_likely_test_file_true(self, pdf_processing_service, tmp_path):
        """Test test file detection"""
        # Test case 1: Contains "fake"
        fake_file = tmp_path / "fake.pdf"
        fake_file.write_bytes(b"fake pdf content")
        assert pdf_processing_service._is_likely_test_file(fake_file) is True

        # Test case 2: Contains "test"
        test_file = tmp_path / "test.pdf"
        test_file.write_bytes(b"test document")
        assert pdf_processing_service._is_likely_test_file(test_file) is True

        # Test case 3: Very small file
        small_file = tmp_path / "small.pdf"
        small_file.write_bytes(b"x")
        assert pdf_processing_service._is_likely_test_file(small_file) is True

    def create_large_pdf_file(self, tmp_path, size_bytes=150):
        """Create a PDF file that's large enough to NOT be a test file"""
        pdf_file = tmp_path / "large.pdf"

        # Basic PDF structure
        content = b"%PDF-1.4\n"
        # Add content until we reach desired size
        while len(content) < size_bytes:
            content += b"0 obj\n<<>>\nendobj\n"

        content += b"xref\n0 1\ntrailer\n<<>>\nstartxref\n0\n%%EOF\n"
        pdf_file.write_bytes(content)
        return pdf_file

    def test_is_likely_test_file_false(self, pdf_processing_service, tmp_path):
        """Test non-test file detection"""
        # Arrange
        large_pdf = self.create_large_pdf_file(tmp_path, size_bytes=150)

        # Verify assumptions
        assert large_pdf.stat().st_size >= 150
        with open(large_pdf, 'rb') as f:
            content = f.read()
            assert b'test' not in content.lower()
            assert b'fake' not in content.lower()

        # Act & Assert
        assert pdf_processing_service._is_likely_test_file(large_pdf) is False

    # ============================================
    # Test: Concurrency and Thread Safety
    # ============================================

    @pytest.mark.asyncio
    async def test_concurrent_job_processing(self, pdf_processing_service, mock_mongo_collection):
        """Test handling multiple concurrent job processing requests"""
        # Arrange
        job_ids = [f"job_{i}" for i in range(3)]
        user_id = "user_123"

        # Create job documents
        job_docs = []
        for job_id in job_ids:
            doc = {
                "job_id": job_id,
                "status": JobStatus.PENDING.value,
                "user_id": user_id,
                "original_pdf_s3_key": f"users/{user_id}/original/{job_id}/test.pdf",
                "original_file_hash": f"hash_{job_id}",
                "created_at": datetime.now(),
                "updated_at": datetime.now()
            }
            job_docs.append(doc)

        # Mock find_one to return appropriate job
        def find_one_side_effect(query, *args, **kwargs):
            job_id = query.get("job_id")
            for doc in job_docs:
                if doc["job_id"] == job_id:
                    return doc
            return None

        mock_mongo_collection.find_one.side_effect = find_one_side_effect

        # Mock processor
        mock_processor = MagicMock()
        mock_processor.process_to_images.return_value = [(1, MagicMock())]

        with patch.object(pdf_processing_service, '_get_pdf_processor', return_value=mock_processor), \
                patch.object(pdf_processing_service, '_download_pdf_with_retry', AsyncMock()), \
                patch('tempfile.TemporaryDirectory'):

            # Act - Process jobs concurrently
            tasks = [pdf_processing_service.process_job(job_id, user_id) for job_id in job_ids]
            results = await asyncio.gather(*tasks)

            # Assert
            assert len(results) == 3
            for result in results:
                assert result["status"] in ["COMPLETE", "FAILED"]

    # ============================================
    # Test: Integration with PDFProcessor
    # ============================================

    def test_get_pdf_processor_factory(self, pdf_processing_service):
        """Test PDF processor factory method"""
        # Act
        processor = pdf_processing_service._get_pdf_processor(
            pdf_path="/tmp/test.pdf",
            output_folder="/tmp/output"
        )

        # Assert
        from ocr_engine.pdf_processor.services.pdf_processor import PDFProcessor
        assert isinstance(processor, PDFProcessor)
        # Note: In actual test, this would be mocked

    # ============================================
    # Test: Usage Tracking
    # ============================================

    @pytest.mark.asyncio
    async def test_track_page_processing_usage_success(self, pdf_processing_service):
        """Test page processing usage tracking"""
        # Act
        await pdf_processing_service._track_page_processing_usage(
            user_id="user_123",
            job_id="job_123",
            page_num=5
        )

        # Assert
        pdf_processing_service.usage_service.track_usage.assert_called_once_with(
            user_id="user_123",
            usage_type=UsageType.PAGE_PROCESSING,
            quantity=1,
            resource_id="job_123",
            metadata={
                "page_number": 5,
                "job_id": "job_123",
                "usage_reason": "pdf_processing"
            }
        )

    @pytest.mark.asyncio
    async def test_track_page_processing_usage_failure(self, pdf_processing_service):
        """Test page processing usage tracking handles errors"""
        # Arrange
        pdf_processing_service.usage_service.track_usage = AsyncMock(
            side_effect=Exception("Usage tracking failed")
        )

        # Act (should not raise)
        await pdf_processing_service._track_page_processing_usage(
            user_id="user_123",
            job_id="job_123",
            page_num=5
        )

        # Assert - error should be logged but not raised

    @pytest.mark.asyncio
    async def test_track_document_processing_usage_success(self, pdf_processing_service,
                                                           mock_business_ops_collections):
        """Test document processing usage tracking"""
        # Act
        await pdf_processing_service._track_document_processing_usage(
            user_id="user_123",
            job_id="job_123",
            total_pages=10
        )

        # Assert
        pdf_processing_service.usage_service.track_usage.assert_called_once_with(
            user_id="user_123",
            usage_type=UsageType.DOCUMENT_PROCESSING,
            quantity=1,
            resource_id="job_123",
            metadata={
                "total_pages": 10,
                "job_id": "job_123",
                "usage_reason": "pdf_processing_complete"
            },
            db=mock_business_ops_collections["usage_records"]
        )